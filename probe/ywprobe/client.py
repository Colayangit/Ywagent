"""httpx 上报客户端：register / heartbeat / reports / backfill（03 §10.2、§10.3）。

HTTPS + 校验平台证书（ca_file 可配）；Bearer 为探针专属身份凭证；
每条带 seq（持久化 SQLite）与 captured_at（UTC）；时间戳+seq 防重放。
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import pathlib
import tempfile

import httpx


def _utcnow_ms() -> int:
    return int(_dt.datetime.now(_dt.timezone.utc).timestamp() * 1000)


class ProbeClient:
    def __init__(self, base_url: str, ca_file: str | None, credential_path: str,
                 timeout_s: float = 10.0, *, probe_id: int | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._credential_path = credential_path
        self._legacy_probe_id = probe_id
        verify = ca_file if ca_file else True  # 系统信任库或指定 CA；不做 verify=False
        self._http = httpx.Client(base_url=self._base, verify=verify, timeout=timeout_s)

    def _credential(self) -> dict:
        p = pathlib.Path(self._credential_path)
        if not p.is_file():
            return {}
        raw = p.read_text(encoding="utf-8").strip()
        if raw.startswith("{"):
            return json.loads(raw)
        return {"identity_secret": raw or None, "probe_id": self._legacy_probe_id}

    def token(self) -> str | None:
        return self._credential().get("identity_secret")

    def save_credential(self, token: str, probe_id: int) -> None:
        """注册成功后凭证写 /var/lib/ywprobe/credential（0600）。"""
        p = pathlib.Path(self._credential_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=p.parent, delete=False) as temp:
            path = pathlib.Path(temp.name)
            path.chmod(0o600)
            json.dump({"identity_secret": token, "probe_id": probe_id}, temp)
        try:
            os.replace(path, p)
        finally:
            path.unlink(missing_ok=True)

    def _headers(self, extra_auth: str | None = None) -> dict:
        tok = extra_auth or self.token()
        h = {"X-Timestamp-Ms": str(_utcnow_ms())}
        if tok:
            h["Authorization"] = f"Bearer {tok}"
        return h

    def register(self, one_time_credential: str, asset_id: str, host: str) -> dict:
        """§10.3 七步注册：一次性凭证 + 资产标识 → 下发专属身份凭证。"""
        r = self._http.post("/api/v1/probes/register", json={"register_token": one_time_credential,
                            "host_info": {"asset_id": asset_id, "host_identifier": host}})
        r.raise_for_status()
        data = r.json()["data"]
        self.save_credential(data["identity_secret"], int(data["probe_id"]))
        return data

    def _post(self, endpoint: str, body: dict) -> dict:
        credentials = self._credential()
        probe_id = credentials.get("probe_id")
        token = credentials.get("identity_secret")
        if probe_id is None or not token:
            raise RuntimeError("缺少探针身份，请先注册探针")
        response = self._http.post(f"/api/v1/probes/{endpoint}", headers=self._headers(token),
                                   json={**body, "probe_id": probe_id})
        response.raise_for_status()
        return response.json()["data"]

    def heartbeat(self, body: dict) -> dict:
        return self._post("heartbeat", {**body, "ts": _dt.datetime.now(_dt.timezone.utc).isoformat()})

    def reports(self, events: list[dict]) -> dict:
        """实时上报；返回 {"results":[{"seq":n,"verdict":"FIRST|DUPLICATE|..."}]}。"""
        return self._post("reports", {"items": events})

    def backfill(self, batch_no: int, rows: list[dict]) -> dict:
        """补传（批次 ≤500，带 batch_no）；判定同 reports。"""
        return self._post("backfill", {"batch_no": str(batch_no), "items": rows})

    def close(self) -> None:
        self._http.close()

    @staticmethod
    def verdicts(resp: dict) -> dict[int, str]:
        """响应 → {seq: verdict}，供确认删除本地行。"""
        out: dict[int, str] = {}
        for item in resp.get("results", []) or resp.get("data", {}).get("results", []):
            if isinstance(item.get("seq"), int) and isinstance(item.get("verdict"), str):
                out[item["seq"]] = item["verdict"]
        return out
