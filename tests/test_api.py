"""API client mapping tests without network access."""

import pytest

from proton_mail_mcp.proton.client import ProtonClient
from proton_mail_mcp.proton.login import LoginResult
from proton_mail_mcp.proton.models import ProtonApiException


class FakeCookies:
    def __init__(self):
        self.items = {}

    def set(self, name, value):
        self.items[name] = value


class FakeResponse:
    def __init__(self, status_code=200, payload=None, content=b'{}'):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = content

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self):
        self.cookies = FakeCookies()
        self.calls = []

    def _call(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.response

    def get(self, url, **kwargs):
        return self._call('get', url, **kwargs)

    def post(self, url, **kwargs):
        return self._call('post', url, **kwargs)

    def put(self, url, **kwargs):
        return self._call('put', url, **kwargs)

    def delete(self, url, **kwargs):
        return self._call('delete', url, **kwargs)


@pytest.fixture
def client():
    login = LoginResult(
        uid='uid',
        user_id='user',
        access_token='access',
        refresh_token='refresh',
        cookies={'AUTH': 'value'},
    )
    session = FakeSession()
    session.response = FakeResponse()
    return ProtonClient(login, session)


# REQ-001
def test_list_messages_uses_expected_endpoint(client):
    client.list_messages('0', 'hello', 2, 10)
    method, url, kwargs = client._session.calls[-1]
    assert method == 'get'
    assert url == 'https://mail.proton.me/api/mail/v4/messages'
    assert kwargs['params'] == {
        'Page': 2,
        'PageSize': 10,
        'Sort': 'Time',
        'Desc': 1,
        'LabelID': '0',
        'Keyword': 'hello',
    }


# REQ-010 / REQ-011
def test_label_and_move_use_expected_payload(client):
    client.label_messages(['m1'], 'tag-1')
    client.move_messages(['m2'], '6')
    assert client._session.calls[-2][1] == 'https://mail.proton.me/api/mail/v4/messages/label'
    assert client._session.calls[-2][2]['json'] == {
        'Action': 1,
        'IDs': ['m1'],
        'LabelID': 'tag-1',
    }
    assert client._session.calls[-1][2]['json'] == {
        'Action': 1,
        'IDs': ['m2'],
        'LabelID': '6',
    }


# REQ-005 / REQ-013
def test_filter_mapping(client):
    client.create_filter('test', sieve='require ["fileinto"];')
    client.delete_filter('filter-1')
    assert client._session.calls[-2][1] == 'https://mail.proton.me/api/mail/v4/filters'
    assert client._session.calls[-2][2]['json']['Sieve'] == 'require ["fileinto"];'
    assert client._session.calls[-1][1] == 'https://mail.proton.me/api/mail/v4/filters/filter-1'


# REQ-023
def test_api_error_does_not_leak_response_body():
    login = LoginResult(
        uid='uid', user_id='user', access_token='access', refresh_token='refresh'
    )
    session = FakeSession()
    session.response = FakeResponse(
        status_code=500,
        payload={'Code': 5001, 'Error': 'secret response body'},
        content=b'{"Code":5001,"Error":"secret response body"}',
    )
    client = ProtonClient(login, session)
    with pytest.raises(ProtonApiException) as exc_info:
        client.list_messages()
    assert 'secret response body' not in str(exc_info.value)
    assert exc_info.value.http_code == 500
    assert exc_info.value.api_code == 5001
