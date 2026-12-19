import io
import json
import ssl
from types import SimpleNamespace
from unittest.mock import Mock, call
from urllib.error import HTTPError

import pytest

from scripts import judge


def configure(monkeypatch, url="https://gateway.invalid/v1/"):
    monkeypatch.setattr(judge, "get_settings", lambda: SimpleNamespace(
        online=True, chat_gateway=SimpleNamespace(api_key="test-only", base_url=url), llm_model="generator"))


def test_https_request_preserves_contract(monkeypatch):
    configure(monkeypatch)
    messages = [{"role": "user", "content": "虚构题"}]
    expected = '{"score":17}'
    opener = Mock()
    opener.open.return_value = io.BytesIO(json.dumps({
        "choices": [{"message": {"content": expected}}]}).encode())
    contexts = []
    real_handler = judge._JudgeHTTPSHandler

    def record_context(*, context):
        contexts.append(context)
        return real_handler(context=context)

    monkeypatch.setattr(judge, "_JudgeHTTPSHandler", record_context)
    build = Mock(return_value=opener)
    monkeypatch.setattr(judge, "build_opener", build)
    assert judge.request_judgment(messages, "judge-only") == expected
    request, = opener.open.call_args.args
    assert request.get_method() == "POST" and request.full_url == "https://gateway.invalid/v1/chat/completions"
    assert request.get_header("Authorization") == "Bearer test-only"
    assert json.loads(request.data) == {"model": "judge-only", "messages": messages,
                                        "temperature": 0, "response_format": {"type": "json_object"}}
    assert opener.open.call_args.kwargs["timeout"] == 35
    assert contexts[0].verify_mode == ssl.CERT_REQUIRED and contexts[0].check_hostname
    redirect = build.call_args.args[1]
    assert redirect.redirect_request(request, None, 302, "", {}, "https://other.invalid/") is None


def test_connect_retries_before_post_body(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(judge.time, "sleep", sleep)
    sockets = [Mock(), Mock(), Mock()]
    attempts = iter(zip(sockets, (ssl.SSLEOFError(), FileNotFoundError(), None)))

    def handshake(conn):
        conn.sock, failure = next(attempts)
        if failure:
            raise failure

    monkeypatch.setattr(judge.HTTPSConnection, "connect", handshake)
    conn = judge._JudgeConnection("gateway.invalid")
    try:
        conn.request("POST", "/judge", body=b"fictional body")
        sleep.assert_has_calls([call(1), call(2)])
        for sock in sockets[:2]:
            sock.close.assert_called_once()
            sock.sendall.assert_not_called()
        assert sockets[-1].sendall.call_args_list.count(call(b"fictional body")) == 1
        assert b"POST /judge" in sockets[-1].sendall.call_args_list[0].args[0]
    finally:
        conn.close()


@pytest.mark.parametrize("failure,attempts", [(ssl.SSLEOFError(), 3), (ssl.SSLCertVerificationError(), 1)])
def test_connect_fails_closed(monkeypatch, failure, attempts):
    handshake = Mock(side_effect=failure)
    sleep = Mock()
    monkeypatch.setattr(judge.HTTPSConnection, "connect", handshake)
    monkeypatch.setattr(judge.time, "sleep", sleep)
    with pytest.raises(type(failure)):
        judge._JudgeConnection("gateway.invalid").request("POST", "/judge", body=b"fictional")
    assert handshake.call_count == attempts and sleep.call_count == attempts - 1


def test_direct_skips_system_proxy(monkeypatch):
    configure(monkeypatch)
    opener = Mock()
    payload = json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode()
    opener.open.side_effect = lambda *args, **kwargs: io.BytesIO(payload)
    seen = []

    def capture(*handlers):
        seen.append(handlers)
        return opener

    monkeypatch.setattr(judge, "build_opener", capture)
    judge.request_judgment([], "judge-only", direct=True)
    judge.request_judgment([], "judge-only")
    assert any(isinstance(h, judge.ProxyHandler) and h.proxies == {} for h in seen[0])
    assert not any(isinstance(h, judge.ProxyHandler) for h in seen[1])


def test_connect_failure_hints_direct_when_proxy_configured(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(judge, "getproxies", lambda: {"https": "http://127.0.0.1:7890"})
    opener = Mock()
    opener.open.side_effect = TimeoutError("sensitive")
    monkeypatch.setattr(judge, "build_opener", lambda *handlers: opener)
    with pytest.raises(judge.JudgeGatewayError, match="--direct"):
        judge.request_judgment([], "judge-only")
    with pytest.raises(judge.JudgeGatewayError, match="TimeoutError") as error:
        judge.request_judgment([], "judge-only", direct=True)
    assert "--direct" not in str(error.value)


def test_https_refuses_offline_and_plaintext(monkeypatch):
    build = Mock(side_effect=AssertionError("不应连接网关"))
    monkeypatch.setattr(judge, "build_opener", build)
    with pytest.raises(judge.JudgeGatewayError, match="OFFLINE"):
        judge.request_judgment([], "judge-only")
    configure(monkeypatch, "http://gateway.invalid/v1")
    with pytest.raises(judge.JudgeGatewayError, match="HTTPS"):
        judge.request_judgment([], "judge-only")
    build.assert_not_called()


@pytest.mark.parametrize("failure,detail", [
    (lambda: HTTPError("https://gateway.invalid", 402, "sensitive body", {}, io.BytesIO(b"private")), "HTTP 402"),
    (lambda: TimeoutError("sensitive request"), "TimeoutError"),
])
def test_gateway_error_is_safe_to_record(monkeypatch, failure, detail):
    configure(monkeypatch)
    opener = Mock()
    opener.open.side_effect = failure()
    monkeypatch.setattr(judge, "build_opener", lambda *handlers: opener)
    with pytest.raises(judge.JudgeGatewayError, match=detail) as error:
        judge.request_judgment([], "judge-only")
    opener.open.assert_called_once()
    assert "sensitive" not in str(error.value) and "private" not in str(error.value)


def run_file(tmp_path):
    path = tmp_path / "run.json"
    rows = [{"id": f"q{i}", "group": group, "answer": "虚构回答", "query": f"虚构问题 {i}",
             "case_meta": [], "trace": {"steps": [{"step": "retrieve", "detail": {
                 "evidence": [], "stop": "clarification"}}]}}
            for i, group in enumerate(("case", "case", "other"), 1)]
    path.write_text(json.dumps(rows), encoding="utf8")
    return SimpleNamespace(input=path, out=None, only=None, workers=1, model="judge-only", direct=False)


@pytest.mark.asyncio
async def test_trial_checkpoint_failure_and_resume(monkeypatch, tmp_path):
    args = run_file(tmp_path)
    dest = args.input.with_suffix(".judge.json")
    monkeypatch.setattr(judge, "rubric", lambda: "虚构评分标准")
    valid = json.dumps(dict(score=17, useful=True, traceable=True, perspective_ok=True,
                            level="L0", reason="虚构理由", issues=[]))
    request = Mock(return_value=valid)
    monkeypatch.setattr(judge, "request_judgment", request)
    args.only = "q1"
    await judge.evaluate(args)
    first = json.loads(dest.read_text(encoding="utf8"))["q1"]
    assert request.call_args.args[1] == first["model"] == "judge-only"
    assert first["score"] == 17 and set(json.loads(dest.read_text(encoding="utf8"))) == {"q1"}

    args.only = None
    request.side_effect = judge.JudgeGatewayError("网关返回 HTTP 402")
    with pytest.raises(SystemExit, match="已保存断点"):
        await judge.evaluate(args)
    saved = json.loads(dest.read_text(encoding="utf8"))
    assert request.call_count == 2 and saved["q1"] == first and "q3" not in saved
    assert saved["q2"]["error"] == "JudgeGatewayError" and "score" not in saved["q2"]

    request.side_effect = None
    await judge.evaluate(args)
    saved = json.loads(dest.read_text(encoding="utf8"))
    assert request.call_count == 4 and saved["q1"] == first
    assert saved["q2"]["score"] == 17 and saved["q3"]["score"] is None
    await judge.evaluate(args)
    assert request.call_count == 4
    args.model = "different-judge"
    await judge.evaluate(args)
    assert request.call_count == 7
    args.only = "missing-id"
    with pytest.raises(SystemExit, match="题号"):
        await judge.evaluate(args)
    assert request.call_count == 7
