import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.users.auth import (
    ensure_mock_user,
    get_current_user,
    validate_mock_auth_environment,
)
from app.users.model import User

USER_ID = UUID("00000000-0000-0000-0000-000000000001")


class MockAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_seed_inserts_without_overwriting(self):
        session = SimpleNamespace(execute=AsyncMock(), commit=AsyncMock())
        factory = MagicMock()
        factory.return_value.__aenter__ = AsyncMock(return_value=session)
        factory.return_value.__aexit__ = AsyncMock(return_value=False)
        settings = SimpleNamespace(
            mock_user_id=USER_ID, mock_user_name="Development User"
        )
        with (
            patch("app.users.auth.get_settings", return_value=settings),
            patch("app.users.auth.AsyncSessionLocal", factory),
        ):
            await ensure_mock_user()
        statement = session.execute.await_args.args[0]
        self.assertIn("ON CONFLICT (id) DO NOTHING", str(statement))
        session.commit.assert_awaited_once()

    async def test_loads_persisted_user_and_reports_missing_user(self):
        user = User(id=USER_ID, display_name="Existing name")
        db = SimpleNamespace(get=AsyncMock(return_value=user))
        with patch(
            "app.users.auth.get_settings",
            return_value=SimpleNamespace(mock_user_id=USER_ID),
        ):
            self.assertIs(await get_current_user(db), user)
            db.get.assert_awaited_once_with(User, USER_ID)
            db.get.return_value = None
            with self.assertRaises(HTTPException) as error:
                await get_current_user(db)
            self.assertEqual(error.exception.status_code, 500)

    def test_environment_guard(self):
        for environment in ("development", "test"):
            with (
                self.subTest(environment=environment),
                patch(
                    "app.users.auth.get_settings",
                    return_value=SimpleNamespace(environment=environment),
                ),
            ):
                validate_mock_auth_environment()
        for environment in ("production", "staging", ""):
            with (
                self.subTest(environment=environment),
                patch(
                    "app.users.auth.get_settings",
                    return_value=SimpleNamespace(environment=environment),
                ),
                self.assertRaises(RuntimeError),
            ):
                validate_mock_auth_environment()

    def test_task_routes_resolve_identity(self):
        user = User(id=USER_ID, display_name="Test")
        calls = []

        def identity():
            calls.append(True)
            return user

        from app.tasks.service import TaskService

        service = SimpleNamespace(list_tasks=AsyncMock(return_value=[]))
        app.dependency_overrides[get_current_user] = identity
        app.dependency_overrides[TaskService] = lambda: service
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        self.assertEqual(client.get("/tasks").json(), [])
        service.list_tasks.assert_awaited_once_with(user, None, None)
        self.assertEqual(len(calls), 1)
        client.get("/")
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
