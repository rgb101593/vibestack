#!/usr/bin/env python3
"""Run the publisher with short-lived Dropbox OAuth from macOS Keychain.

The credential configuration contains only app identity and Keychain labels.
Secret values stay in process memory; they are never passed in command arguments.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

import publisher


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise publisher.PublicationError('OAuth redirects are not permitted')


def access_token(credentials):
    try:
        config = json.loads(publisher.regular_file(Path(credentials), 4000))
        if set(config) != {'app_key', 'keychain_service', 'app_secret_account', 'refresh_token_account'}:
            raise ValueError()
        for value in config.values():
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9._:/-]{1,120}', value):
                raise ValueError()
        secrets = []
        for account in ('app_secret_account', 'refresh_token_account'):
            result = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', config['keychain_service'],
                                     '-a', config[account], '-w'], capture_output=True, text=True, timeout=15)
            value = result.stdout.strip()
            if result.returncode or not 8 <= len(value) <= 4096 or any(c.isspace() for c in value):
                raise ValueError()
            secrets.append(value)
        payload = urllib.parse.urlencode({'grant_type': 'refresh_token', 'client_id': config['app_key'],
                                         'client_secret': secrets[0], 'refresh_token': secrets[1]}).encode()
        request = urllib.request.Request('https://api.dropboxapi.com/oauth2/token', data=payload,
                                         headers={'Content-Type': 'application/x-www-form-urlencoded'})
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as response:
            data = json.loads(response.read(32000))
        token = data['access_token']
        if not isinstance(token, str) or not 20 <= len(token) <= 8192 or any(c.isspace() for c in token):
            raise ValueError()
        return token
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, urllib.error.URLError):
        raise publisher.PublicationError('Dropbox credential refresh unavailable; credentials were not logged') from None


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--credentials', required=True)
    args, remaining = parser.parse_known_args()
    previous = os.environ.get('VIBESTACK_DROPBOX_TOKEN')
    try:
        os.environ['VIBESTACK_DROPBOX_TOKEN'] = access_token(args.credentials)
        sys.argv = [sys.argv[0]] + remaining
        publisher.main()
    except publisher.PublicationError as exc:
        raise SystemExit(str(exc))
    finally:
        if previous is None: os.environ.pop('VIBESTACK_DROPBOX_TOKEN', None)
        else: os.environ['VIBESTACK_DROPBOX_TOKEN'] = previous


if __name__ == '__main__': main()
