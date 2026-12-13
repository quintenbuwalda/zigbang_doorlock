"""Exercise the observer without HA, broker, physical lock or account."""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

# Load only the protocol/client modules, skipping Home Assistant setup.
pkg = types.ModuleType("fixture_integration")
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/zigbang_doorlock")]
sys.modules[pkg.__name__] = pkg
from fixture_integration import relay_client as rc
from fixture_integration.protocol import build_trigger_unlock

DEVICE = "SHP-A30EN.001122334455"
OTHER = "SHP-A30EN.112233445566"
TOPIC = f"ocp/service/{DEVICE}"


class TestLocking(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clock = patch("fixture_integration.locking.time", return_value=1000)
        clock.start()
        self.addCleanup(clock.stop)
        self.learned = []
        self.client = rc.RelayClient("localhost", 9883, {DEVICE, OTHER}, lambda *_: None,
            {DEVICE: "local", OTHER: "other"}, {DEVICE, OTHER}, on_session=lambda *_: None,
            on_lock_capable=self.learned.append)
        self.client.publish = AsyncMock(side_effect=self.respond)

    async def send(self, frame, topic=TOPIC, retained=False):
        frame = {"tpId": DEVICE, "sId": "service", **frame}
        await self.client._route(topic, json.dumps(frame).encode(), retained=retained)

    async def event(self, stamp, locked=True, **kw):
        await self.send(dict(msgCode="IDPEVENT", msgDate=1000000 + stamp,
                             data=dict(msgCategory=622, locked=locked)), "ocp/dataBus", **kw)

    async def request(self, value=True, **kw):
        await self.send(dict(msgDate=1000000, msgCode="MSGBA0300001", msgType="Q", funcType="030",
            data=dict(func=407, arg=dict(locked=value, access="SVR", pin="app"))), **kw)

    async def learn(self):
        await self.request()
        await self.event(1)
        self.assertEqual(self.learned, [DEVICE])

    async def respond(self, topic, msg):
        if msg["data"]["func"] == 508:
            await self.send(dict(msgCode="MSGBA0300002", msgId=msg["msgId"], msgType="A",
                                 funcType="030", resCode="200"))
        else:
            await self.event(2)

    async def test_success(self):
        await self.learn()
        await self.client.async_lock(DEVICE)
        wake, command = self.client.publish.await_args_list
        self.assertEqual(wake.args[1]["data"]["func"], 508)
        self.assertEqual(command.args[0], TOPIC)
        self.assertEqual(command.args[1]["data"]["arg"], dict(locked=True, pin="local", access="SVR"))
        self.assertFalse(self.client.can_lock(OTHER))
        self.assertEqual(self.client._pending_acks, {})
        self.assertIsNone(self.client._locking[DEVICE].result)

    async def test_no_evidence(self):
        await self.request(retained=True)
        await self.event(1)
        await self.request(False)
        await self.event(2)
        await self.request()
        await self.event(3, retained=True)
        await self.event(4, False)
        await self.request(topic="ocp/other")
        await self.event(5)
        with self.assertRaises(rc.RelayUnlockError):
            await self.client.async_lock(DEVICE)
        self.client.publish.assert_not_called()

    async def test_delayed_report(self):
        await self.request()
        await self.event(-60000)
        self.assertFalse(self.client.can_lock(DEVICE))

    async def test_same_session_reconnect_during_wake(self):
        await self.learn()
        async def reconnect(topic, msg):
            await self.send(dict(online=False), "relay/session/" + DEVICE)
            await self.respond(topic, msg)
        self.client.publish.side_effect = reconnect
        with self.assertRaises(rc.RelayUnlockError):
            await self.client.async_lock(DEVICE)
        self.assertEqual(self.client.publish.await_count, 1)

    async def test_wrong_device(self):
        await self.learn()
        with self.assertRaises(rc.RelayUnlockError):
            await self.client.async_lock(OTHER)
        self.client.publish.assert_not_called()

    async def test_expired(self):
        with patch("fixture_integration.locking.monotonic", side_effect=[0, 11]):
            await self.request()
            await self.event(1)
        self.assertFalse(self.client.can_lock(DEVICE))

    async def test_rejection(self):
        await self.learn()
        async def reject(topic, msg):
            await self.send(dict(msgCode="MSGBA0300002", msgId=msg["msgId"], msgType="A",
                                 funcType="030", resCode="400"))
        self.client.publish.side_effect = reject
        with self.assertRaises(rc.RelayUnlockError):
            await self.client.async_lock(DEVICE)
        self.assertEqual(self.client.publish.await_count, 1)

    async def test_timeout(self):
        await self.learn()
        self.client.publish.side_effect = None
        with patch.object(rc, "_ACK_TIMEOUT", 0.001), self.assertRaises(rc.RelayUnlockError):
            await self.client.async_lock(DEVICE)
        self.assertFalse(self.client._pending_acks)
        self.assertEqual(self.client.publish.await_count, 1)

    async def test_disconnect(self):
        await self.learn()
        async def disconnect(topic, msg):
            if msg["data"]["func"] == 508:
                return await self.respond(topic, msg)
            await self.event(1)
            await self.event(2, retained=True)
            await self.send(dict(online=False), "relay/session/" + DEVICE)
        self.client.publish.side_effect = disconnect
        with self.assertRaises(rc.RelayUnlockError):
            await self.client.async_lock(DEVICE)

    def test_unlock_unchanged(self):
        self.assertIs(build_trigger_unlock("service", DEVICE, "local")[1]["data"]["arg"]["locked"], False)
