"""生产环境安全配置和文档暴露边界。"""
from pathlib import Path

from app.main import EXPOSE_API_DOCS


ROOT = Path(__file__).resolve().parents[2]


def test_current_development_environment_keeps_api_docs_available():
    # 本地开发仍需要 Swagger 做接口联调；生产/预发布由环境值关闭。
    assert EXPOSE_API_DOCS is True


def test_server_smoke_script_does_not_start_on_import():
    source = (ROOT / "backend/test_start.py").read_text(encoding="utf-8")
    assert "if __name__ == \"__main__\":" in source
    assert "uvicorn.run(app" in source
