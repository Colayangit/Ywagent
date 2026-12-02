"""seed_model_provider.py：一条命令配置默认模型路由（M0-MG，部署便捷入口）。

两种模型服务配置方式（均不硬编码地址，任选其一或并存——DB 优先）：
  方式一（DB 配置，本脚本）：设置环境变量后执行
      OPS_LLM_BASE_URL=http://llm.internal:8000/v1 \
      OPS_LLM_API_KEY=sk-xxx \
      OPS_LLM_MODEL=qwen2.5-72b-instruct \
      python scripts/seed_model_provider.py
    写入 model_provider / model_config(CHAT) / model_route(priority=100,
    route_key=NULL 平台默认) 各一行；api_key 以 AES-256-GCM 密文落
    model_provider.api_key_cipher，库中无明文。重复执行按 name/UX 幂等更新。
  方式二（环境变量兜底）：不落库，网关 resolve 无 DB 路由时自动回退
      OPS_LLM_BASE_URL / OPS_LLM_API_KEY / OPS_LLM_MODEL
    （backend/settings.py OPS_ 前缀；适合容器部署一条 env 生效）。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select  # noqa: E402

from backend.core.engines.model_gateway.engine import encrypt_secret  # noqa: E402
from backend.core.engines.model_gateway.models import (  # noqa: E402
    ModelConfig,
    ModelProvider,
    ModelRoute,
)
from backend.settings import get_settings  # noqa: E402
from backend.shared.common.timeutil import utcnow  # noqa: E402
from backend.shared.persistence.base import create_engine_and_sessionmaker  # noqa: E402

PRIORITY_DEFAULT = 100


def main() -> int:
    base_url = get_settings().llm_base_url
    model_name = get_settings().llm_model
    if not base_url or not model_name:
        print("缺少 OPS_LLM_BASE_URL / OPS_LLM_MODEL 环境变量，无法 seed。"
              "示例：OPS_LLM_BASE_URL=http://llm:8000/v1 OPS_LLM_MODEL=qwen2.5-72b "
              "python scripts/seed_model_provider.py")
        return 2

    _, sessionmaker = create_engine_and_sessionmaker()
    api_key = get_settings().llm_api_key
    now = utcnow()
    with sessionmaker() as session, session.begin():
        provider = session.execute(
            select(ModelProvider).where(ModelProvider.name == "env-seeded")
        ).scalar_one_or_none()
        if provider is None:
            provider = ModelProvider(name="env-seeded", base_url=base_url.rstrip("/"),
                                     enabled=True, created_at=now, created_by="seed",
                                     updated_at=now, updated_by="seed")
            session.add(provider)
            session.flush()
        provider.base_url = base_url.rstrip("/")
        provider.api_key_cipher = encrypt_secret(api_key) if api_key else None

        config = session.execute(
            select(ModelConfig).where(
                ModelConfig.provider_id == provider.provider_id,
                ModelConfig.capability == "CHAT",
            )
        ).scalar_one_or_none()
        if config is None:
            config = ModelConfig(provider_id=provider.provider_id, model_name=model_name,
                                 capability="CHAT", enabled=True, created_at=now,
                                 created_by="seed", updated_at=now, updated_by="seed")
            session.add(config)
            session.flush()
        config.model_name = model_name

        route = session.execute(
            select(ModelRoute).where(
                ModelRoute.capability == "CHAT",
                ModelRoute.route_key.is_(None),
                ModelRoute.config_id == config.config_id,
            )
        ).scalar_one_or_none()
        if route is None:
            session.add(ModelRoute(capability="CHAT", route_key=None,
                                   config_id=config.config_id, priority=PRIORITY_DEFAULT,
                                   enabled=True, created_at=now, created_by="seed",
                                   updated_at=now, updated_by="seed"))
        route = route  # 已存在则保持 priority
        session.flush()

    print(f"seed 完成：provider=env-seeded base_url={base_url} model={model_name} "
          f"capability=CHAT priority={PRIORITY_DEFAULT} route_key=NULL(平台默认)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
