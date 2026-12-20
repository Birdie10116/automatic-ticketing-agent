"""启动本地票务监控台。

用法：python run.py
默认监听 http://127.0.0.1:8000（可在 .env 中修改 HOST/PORT）。
"""

from __future__ import annotations

import sys
import logging
import re

import uvicorn

from app.config import Settings
from app.main import create_app


class _RedactTokenFilter(logging.Filter):
    """避免一次性收银台 token 出现在 uvicorn access log 的查询串里。"""

    _pattern = re.compile(r"([?&](?:token|access_token)=)[^&\s\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self._pattern.sub(r"\1[redacted]", arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
        except Exception:  # noqa: BLE001
            pass
        return True


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    logging.getLogger("uvicorn.access").addFilter(_RedactTokenFilter())
    settings = Settings.from_env()
    settings.validate()
    app = create_app(settings)
    mode = {
        "demo": "演示模式（模拟数据，不产生真实订单）",
        "bilibili": "Bilibili 会员购真实接入",
        "damai": "大麦网真实接入 · 仅监控提醒（不自动下单）",
    }.get(settings.provider, settings.provider)
    print("")
    print("  在场 ZAICHANG · 票务监控台")
    print("  ─────────────────────────────────────────")
    print(f"  访问地址   http://{settings.host}:{settings.port}")
    print(f"  运行模式   {mode}")
    if settings.using_default_password:
        print("  访问密码   ticket-demo（演示默认，可在 .env 的 ACCESS_PASSWORD 修改）")
    else:
        print("  访问密码   已通过 ACCESS_PASSWORD 配置")
    if settings.provider == "bilibili":
        print("  提示       真实模式需扫码登录 Bilibili；创建订单后请在官方 App 完成支付。")
    if settings.provider == "damai":
        print("  提示       大麦票档接口需人工完成安全验证：加载/开始监控前点击「大麦验证」。")
        print("              发现可购票档后仅提醒，不自动下单；请前往大麦官方渠道购买。")
    print("  停止服务   Ctrl + C")
    print("")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
