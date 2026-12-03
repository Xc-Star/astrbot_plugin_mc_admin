from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
from wireup import injectable


@injectable
class AsyncHttpClient:
    def __init__(
        self,
        timeout: float = 10.0,
        headers: Mapping[str, str] | None = None,
        follow_redirects: bool = True,
    ):
        self._client = httpx.AsyncClient(
            timeout=timeout,
            headers=dict(headers or {}),
            follow_redirects=follow_redirects,
        )

    async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        response = await self._client.request(method, url, **kwargs)
        response.raise_for_status()
        return response

    async def get(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("POST", url, **kwargs)

    async def get_json(self, url: str, **kwargs) -> Any:
        response = await self.get(url, **kwargs)
        return response.json()

    async def post_json(self, url: str, **kwargs) -> Any:
        response = await self.post(url, **kwargs)
        return response.json()

    async def close(self):
        await self._client.aclose()
