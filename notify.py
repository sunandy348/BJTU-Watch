"""PushPlus 个人微信渠道。只向固定 HTTPS 地址发送，不跟随重定向。"""

import http.client
import json
import re
import ssl


class PushError(Exception):
    """可直接展示给用户的错误。仅确定未送达且适合重试时设置 retryable。"""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def validate_token(token: str) -> str:
    value = token.strip() if isinstance(token, str) else ""
    if not value:
        raise PushError("请先填写 PushPlus 消息令牌。")
    if not re.fullmatch(r"[A-Za-z0-9_.~-]{12,256}", value):
        raise PushError("令牌格式有误，请只粘贴 PushPlus 令牌，不要包含网址或空格。")
    return value


def send(token: str, title: str, content: str) -> None:
    """返回表示 PushPlus 已受理。最终到达情况请在微信中确认。"""
    payload = {
        "token": validate_token(token),
        "title": title,
        "content": content,
        "template": "txt",
        "channel": "wechat",
    }
    if not isinstance(content, str) or not content.strip():
        raise PushError("微信消息内容不能为空。")
    if not isinstance(title, str) or len(title) > 100 or len(content) > 20000:
        raise PushError("请将标题控制在 100 字、正文控制在 2 万字以内。")

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    conn = http.client.HTTPSConnection("www.pushplus.plus", timeout=10)
    submitted = False
    try:
        conn.connect()
        # 一旦开始发送，发生网络故障时不能确定服务端是否已收到消息。
        submitted = True
        conn.request("POST", "/send", body, {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        })
        with conn.getresponse() as response:
            if 300 <= response.status < 400:
                raise PushError("拒绝 PushPlus 重定向，未转发令牌。")
            if response.status == 429:
                raise PushError("PushPlus 请求过于频繁，请稍后再试。")
            if response.status != 200:
                raise PushError("PushPlus 响应异常，受理情况未知，请核对推送记录。")
            raw = response.read(65537)
    except ssl.SSLCertVerificationError:
        raise PushError("PushPlus 证书验证失败，请检查网络和系统时间。") from None
    except TimeoutError:
        if submitted:
            raise PushError("PushPlus 响应超时，可能已受理，请先查看微信。") from None
        raise PushError("连接 PushPlus 超时，尚未发送。", retryable=True) from None
    except (OSError, http.client.HTTPException):
        if submitted:
            raise PushError("推送连接中断，可能已受理，请先查看微信。") from None
        raise PushError("无法连接 PushPlus，请检查网络。", retryable=True) from None
    finally:
        conn.close()

    # 只解释状态码，不向界面或日志转交可能包含令牌的响应内容。
    try:
        result = json.loads(raw) if len(raw) <= 65536 else None
    except (ValueError, RecursionError):
        result = None
    code = str(result.get("code")) if isinstance(result, dict) else ""
    if code == "200":
        return
    reason = {
        "900": "PushPlus 已限制发送，请停止请求并查看账号额度。",
        "903": "PushPlus 令牌无效，请重新填写。",
        "905": "PushPlus 账号尚未实名认证，请先在官网完成认证。",
        "429": "PushPlus 请求过于频繁，请稍后再试。",
        "404": "PushPlus 未命中消息规则，请检查推送设置。",
        "500": "PushPlus 服务异常，请稍后重试。",
        "999": "PushPlus 参数校验失败，请检查推送设置。",
    }
    raise PushError(reason.get(code, "PushPlus 未确认受理，请检查推送记录。"),
                    retryable=(code == "500"))
