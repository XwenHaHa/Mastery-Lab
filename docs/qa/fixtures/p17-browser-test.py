"""P1.7 BrowserDriver offline contract tests. Never load source credentials/model."""
from pathlib import Path
import importlib
import inspect
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import p17_real_teaching as qa


class DriverContracts(unittest.TestCase):
    def driver(self):
        self.assertTrue((qa.HERE / 'p17_browser.py').is_file(), 'BrowserDriver module is missing')
        return importlib.import_module('p17_browser')

    def test_import_and_call_contract(self):
        module = self.driver()
        cls = module.BrowserDriver
        inspect.signature(cls).bind(object(), 'token', qa.HERE / 'unused', qa.Redactor(), None)
        for name, args in {
            'start': (), 'open_subject': ({},), 'check_supported': (),
            'act': ({}, {}, 'ANSWER', {}, 1), 'capture': ({}, 'shot'),
            'restore': ({},), 'restore_and_archive': ({},), 'close': (),
        }.items():
            self.assertTrue(callable(getattr(cls, name, None)), name)
            inspect.signature(getattr(cls, name)).bind(None, *args)

    def test_remote_and_unmarked_targets_rejected_before_browser(self):
        module = self.driver()
        for base in ('http://remote.invalid:8000', 'https://remote.invalid', 'http://localhost.evil.invalid'):
            with self.assertRaises(qa.QAError):
                module.BrowserDriver(SimpleNamespace(base=base), 'token', qa.ROOT / 'data', qa.Redactor(), None)
        with self.assertRaises(qa.QAError):
            module.BrowserDriver(SimpleNamespace(base='http://127.0.0.1:8000'), 'token', qa.ROOT / 'data', qa.Redactor(), None)

    def test_sse_is_actual_and_errors_preserved(self):
        module = self.driver()
        response = SimpleNamespace(status=200, headers={'content-type': 'text/event-stream'},
                                   text=lambda: 'event: error\ndata: {"message":"offline blocked"}\n\n')
        self.assertEqual(module.response_events(response), [{'event': 'error', 'data': {'message': 'offline blocked'}}])
        with self.assertRaises(qa.QAError):
            qa.require_done(module.response_events(response))
        with self.assertRaises(qa.QAError):
            module.response_events(SimpleNamespace(status=403, headers={}, text=lambda: 'denied'))

    def test_http_default_gate_precedes_run_creation(self):
        args = qa.parser().parse_args(['--api-only'])
        # Pure gate test, no execution of --confirm-real or --allow-remote-http.
        self.assertFalse(args.confirm_real)
        self.assertFalse(args.allow_remote_http)
        self.assertEqual(qa.transport_policy('http://remote.invalid/v1'), 'blocked-remote-http')
        with patch.object(qa, 'readiness', return_value=2) as readiness, patch.object(qa, 'create_run') as create:
            self.assertEqual(qa.run(args), 2)
            readiness.assert_called_once_with(args)
            create.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
