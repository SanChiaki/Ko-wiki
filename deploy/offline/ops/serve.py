"""Linux service wrapper. Bind the stock server to loopback; never use demo or desktop tools."""

import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit


def ensure(value, msg):
    if not value:
        raise SystemExit(msg)


def check_url(raw):
    q = urlsplit(raw)
    ensure(
        q.scheme == "https"
        and q.hostname
        and q.netloc == q.netloc.strip()
        and not q.query
        and not q.fragment
        and not q.username
        and not q.password
        and re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]+)?", q.netloc)
        and (q.port is None or 0 < q.port < 65536)
        and not any(c.isspace() or c in "#?" for c in raw),
        "服务需要不带凭据、参数或片段的 HTTPS 地址。",
    )
    return q


def main(registry=None):
    os.umask(0o077)
    origin = os.getenv("KO_STUDIO_ORIGIN", "")
    ensure(not check_url(origin).path, "KO_STUDIO_ORIGIN 请填完整来源，省略路径与尾部斜线。")
    for key in ("KOWIKI_MODEL_PROVIDER", "KOWIKI_DSH_PROJECTS", "KOWIKI_MODEL_KEY"):
        ensure(not os.getenv(key), "服务启动器拒绝外部提供方和明文环境令牌，请使用凭据文件")
    target = os.getenv("KOWIKI_MODEL_URL", "")
    model = os.getenv("KOWIKI_MODEL", "")
    approved = os.getenv("KO_MODEL_ORIGIN", "")
    cred = os.getenv("CREDENTIALS_DIRECTORY")
    tokenfile = Path(cred) / "ko-model-key" if cred else None
    if target or model or approved or (tokenfile and tokenfile.is_file()):
        url = check_url(target)
        ensure(
            model.strip() and approved == "https://" + url.netloc and url.path not in ("", "/"),
            "请指定完整内网模型端点、允许的源和模型 ID。",
        )
        if tokenfile and tokenfile.is_file():
            secret = tokenfile.read_text(encoding="utf-8").strip()
            ensure(secret and all(32 < ord(c) < 127 for c in secret), "凭据格式错误。")
            os.environ["KOWIKI_MODEL_KEY"] = secret
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
    from kowiki.studio import sdk

    return sdk.run(
        registry or sdk.Registry(),
        ["studio", "serve", "--dir", "/var/lib/ko-studio", "--port", "8766", "--origin", origin],
    )


if __name__ == "__main__":
    raise SystemExit(main())
