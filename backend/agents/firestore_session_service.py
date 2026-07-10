"""Firestore-backed session service for Google ADK.

Cloud Run のスケールアウト・リビジョン切替でも会話履歴が消えないよう、
Session を Firestore に永続化する。

デフォルトの `InMemorySessionService` は単一プロセスのメモリに保持するため、
以下のケースで session が消える:
- Cloud Run リビジョン切替 (デプロイ) で旧インスタンスが停止
- スケールアウト時のインスタンス間ルーティング
- アイドルスケールダウン (min-instances=0 のコールドスタート)

FirestoreSessionService はこれらを解消する。
"""

from __future__ import annotations

import time
from typing import Any, override
import uuid

from google.adk.errors.already_exists_error import AlreadyExistsError
from google.adk.events.event import Event
from google.adk.sessions import Session
from google.adk.sessions.base_session_service import (
    BaseSessionService,
    GetSessionConfig,
    ListSessionsResponse,
)
from google.cloud import firestore

from config import settings

_COLLECTION = "adk_sessions"


def _doc_id(app_name: str, user_id: str, session_id: str) -> str:
    """Firestore ドキュメントIDは / を含めない一意の文字列。
    3 要素を `__` で結合して安全に扱う。
    """
    return f"{app_name}__{user_id}__{session_id}"


def _session_to_dict(session: Session) -> dict[str, Any]:
    return {
        "app_name": session.app_name,
        "user_id": session.user_id,
        "id": session.id,
        "state": session.state or {},
        "events": [e.model_dump(mode="json") for e in session.events],
        "last_update_time": session.last_update_time,
    }


def _dict_to_session(data: dict[str, Any]) -> Session:
    events = [Event.model_validate(e) for e in data.get("events") or []]
    return Session(
        app_name=data["app_name"],
        user_id=data["user_id"],
        id=data["id"],
        state=data.get("state") or {},
        events=events,
        last_update_time=data.get("last_update_time") or 0.0,
    )


class FirestoreSessionService(BaseSessionService):
    """Firestore に session を永続化する SessionService。

    データモデル:
        adk_sessions/{app_name}__{user_id}__{session_id}
          fields:
            - app_name, user_id, id
            - state (dict)
            - events (list of serialized Event)
            - last_update_time (float)
    """

    def __init__(self) -> None:
        self._db = firestore.AsyncClient(project=settings.google_cloud_project)

    def _doc_ref(
        self, app_name: str, user_id: str, session_id: str
    ) -> firestore.AsyncDocumentReference:
        return self._db.collection(_COLLECTION).document(_doc_id(app_name, user_id, session_id))

    @override
    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> Session:
        sid = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
        existing_doc = await self._doc_ref(app_name, user_id, sid).get()
        if existing_doc.exists:
            raise AlreadyExistsError(f"Session with id {sid} already exists.")

        session = Session(
            app_name=app_name,
            user_id=user_id,
            id=sid,
            state=state or {},
            events=[],
            last_update_time=time.time(),
        )
        await self._doc_ref(app_name, user_id, sid).set(_session_to_dict(session))
        return session

    @override
    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        config: GetSessionConfig | None = None,
    ) -> Session | None:
        doc = await self._doc_ref(app_name, user_id, session_id).get()
        if not doc.exists:
            return None
        session = _dict_to_session(doc.to_dict() or {})

        if config:
            if config.num_recent_events is not None:
                if config.num_recent_events == 0:
                    session.events = []
                else:
                    session.events = session.events[-config.num_recent_events :]
            if config.after_timestamp:
                session.events = [
                    e for e in session.events if e.timestamp >= config.after_timestamp
                ]
        return session

    @override
    async def delete_session(self, *, app_name: str, user_id: str, session_id: str) -> None:
        await self._doc_ref(app_name, user_id, session_id).delete()

    @override
    async def list_sessions(
        self, *, app_name: str, user_id: str | None = None
    ) -> ListSessionsResponse:
        query = self._db.collection(_COLLECTION).where("app_name", "==", app_name)
        if user_id is not None:
            query = query.where("user_id", "==", user_id)

        sessions: list[Session] = []
        async for doc in query.stream():
            data = doc.to_dict() or {}
            s = _dict_to_session(data)
            s.events = []  # 一覧では event 本体を返さない (InMemory と同挙動)
            sessions.append(s)
        return ListSessionsResponse(sessions=sessions)

    @override
    async def append_event(self, session: Session, event: Event) -> Event:
        if event.partial:
            return event

        # base クラスが session.events.append(event) と state 反映を行う
        await super().append_event(session=session, event=event)
        session.last_update_time = event.timestamp

        # Firestore に session 全体を上書き保存
        await self._doc_ref(session.app_name, session.user_id, session.id).set(
            _session_to_dict(session)
        )
        return event
