import io
import json
import socket
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from glab.core import fetch, fetch_options

class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.spec = {'id': 'S1', 'url': 'https://example.org/report'}
        self.body = b'Lake Example has a documented cyanobacterial bloom. ' * 3
        self.opener = Mock()
        for target, value in [('glab.core.public_url', None), ('glab.core.build_opener', self.opener), ('glab.core.time.sleep', None)]:
            mock = patch(target, return_value=value); mock.start(); self.addCleanup(mock.stop)
    def response(self, raw=None, content_type='text/plain'):
        response = io.BytesIO(self.body if raw is None else raw)
        response.headers = {'Content-Type': content_type}
        return response
    def receipt(self):
        return json.loads((self.root/'fetches/S1.json').read_text())['attempts']
    def test_timeout_recovery_preserves_failed_attempt(self):
        self.opener.open.side_effect = [URLError(TimeoutError()), self.response()]
        source = fetch(self.spec, self.root, self.root, retries=2)
        self.assertEqual(source['text'], self.body.decode()); self.assertEqual(source['fetch_attempts'], 2)
        self.assertEqual([x['result'] for x in self.receipt()], ['failed', 'downloaded'])
    def test_transient_http_retry_is_bounded(self):
        self.opener.open.side_effect = HTTPError(self.spec['url'], 503, 'secret body', {}, None)
        with self.assertRaisesRegex(ValueError, 'HTTP 503; attempts=3'):
            fetch(self.spec, self.root, self.root, retries=2)
        self.assertEqual(self.opener.open.call_count, 3); self.assertEqual(len(self.receipt()), 3)
        self.assertNotIn('secret body', (self.root/'fetches/S1.json').read_text())
    def test_permanent_or_rate_limited_http_not_retried(self):
        for code, headers in [(403, {}), (404, {}), (429, {}), (503, {'Retry-After': '60'})]:
            with self.subTest(code=code):
                self.opener.open.reset_mock()
                self.opener.open.side_effect = HTTPError(self.spec['url'], code, 'private', headers, None)
                with self.assertRaisesRegex(ValueError, f'HTTP {code}; attempts=1'):
                    fetch(self.spec, self.root, self.root, retries=2)
                self.assertEqual(self.opener.open.call_count, 1)
    def test_tls_and_permanent_dns_are_not_retried(self):
        for error in [ssl.SSLCertVerificationError('private'), socket.gaierror(socket.EAI_NONAME, 'private')]:
            self.opener.open.reset_mock(); self.opener.open.side_effect = URLError(error)
            with self.assertRaisesRegex(ValueError, 'attempts=1'):
                fetch(self.spec, self.root, self.root, retries=2)
            self.assertEqual(self.opener.open.call_count, 1)
    def test_oversize_is_not_retried_or_saved_as_complete(self):
        self.opener.open.return_value = self.response()
        with self.assertRaisesRegex(ValueError, 'byte limit'):
            fetch(self.spec, self.root, self.root, max_bytes=50, retries=2)
        self.assertEqual(self.opener.open.call_count, 1)
        self.assertFalse((self.root/'sources/S1.raw').exists()); self.assertEqual(self.receipt()[0]['result'], 'blocked')
    def test_large_pdf_with_explicit_limit_preserves_all_text_and_raw(self):
        raw = b'%PDF-1.4\n' + b'x' * 4_000_001
        self.opener.open.return_value = self.response(raw, 'application/pdf')
        converted = subprocess.CompletedProcess([], 0, stdout=self.body, stderr=b'')
        with patch('glab.core.subprocess.run', return_value=converted) as convert:
            source = fetch(self.spec, self.root, self.root, max_bytes=5_000_000)
        self.assertEqual(convert.call_args.kwargs['input'], raw)
        self.assertEqual((self.root/'sources/S1.raw').read_bytes(), raw); self.assertEqual(source['text'], self.body.decode())
    def test_limits_checked_before_network(self):
        for kwargs in [{'max_bytes': 50_000_001}, {'max_bytes': True}, {'retries': 3}, {'retries': -1}, {'timeout': 0}, {'timeout': float('nan')}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                fetch(self.spec, self.root, self.root, **kwargs)
        self.opener.open.assert_not_called()
    def test_defaults_do_not_expand_download_or_retry_budget(self):
        self.assertEqual(fetch_options({}), {'max_bytes': 4_000_000, 'retries': 0, 'timeout': 30})
        self.opener.open.side_effect = TimeoutError()
        with self.assertRaisesRegex(ValueError, 'attempts=1'):
            fetch(self.spec, self.root, self.root)
