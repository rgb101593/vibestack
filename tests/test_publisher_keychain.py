import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
import publisher_keychain as auth
import publisher


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name).resolve() / 'credentials.json'
        self.path.write_text(json.dumps({'app_key':'fixture-key','keychain_service':'fixture-service',
                                        'app_secret_account':'secret-label','refresh_token_account':'refresh-label'}))

    def test_secrets_only_in_https_body_and_no_logs(self):
        calls=[]
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,limit): return json.dumps({'access_token':'synthetic-token-1234567890'}).encode()
        class Opener:
            def open(self,request,timeout): calls.append(request);return Response()
        out=io.StringIO()
        with patch.object(auth.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'synthetic-keychain-secret','')), patch.object(auth.urllib.request,'build_opener',return_value=Opener()), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            token=auth.access_token(self.path)
        self.assertEqual(token,'synthetic-token-1234567890')
        self.assertEqual(out.getvalue(),'')
        self.assertEqual(calls[0].full_url,'https://api.dropboxapi.com/oauth2/token')
        self.assertNotIn('synthetic-keychain-secret',str(calls[0].headers))

    def test_failed_keychain_read_is_sanitized(self):
        with patch.object(auth.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'synthetic-secret','private stderr')):
            with self.assertRaises(publisher.PublicationError) as exc: auth.access_token(self.path)
        self.assertNotIn('synthetic-secret',str(exc.exception));self.assertNotIn('private stderr',str(exc.exception))

    def test_redirect_and_unknown_config_rejected(self):
        with self.assertRaises(publisher.PublicationError):
            auth.NoRedirect().redirect_request(None,None,302,'',{},'https://outside.invalid')
        self.path.write_text('{"token":"should-not-be-configured"}')
        with self.assertRaises(publisher.PublicationError): auth.access_token(self.path)
