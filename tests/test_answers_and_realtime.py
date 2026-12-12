from instructional_assistant import answers
from instructional_assistant.library import Passage
from instructional_assistant.realtime import build_url, session_config
from instructional_assistant.speech import clean_for_speech, split_sentences


def test_request_includes_numbered_passages_and_rules():
    p = [Passage("C:/d/m.pdf", "m.pdf", 12, "Wait 5 minutes.", "2026-08-01", "Manual")]
    system, messages = answers.build_request("Profile text.", "How long?", p, use_documents=True)
    assert "Profile text." in system and answers.NOT_FOUND in system
    assert "[1] m.pdf, page 12 (file modified 2026-08-01), title: Manual" in messages[0]["content"]


def test_general_mode_has_no_passages():
    system, messages = answers.build_request("P", "Q?", [], use_documents=False)
    assert "general knowledge" in system and messages[0]["content"] == "Q?"


def test_not_found_detection():
    assert answers.is_not_found(answers.NOT_FOUND + " I would need the drive manual.")
    assert not answers.is_not_found("Wait 5 minutes [1].")


def test_speech_text_drops_citations():
    assert clean_for_speech("Wait **5 minutes** [1][2]. Then test [3].") == "Wait 5 minutes. Then test."
    assert split_sentences("One. Two? Three!") == ["One.", "Two?", "Three!"]


def test_realtime_urls():
    url, is_openai = build_url("", "")
    assert is_openai and url == "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1"
    assert build_url("ws://mac.local:8765/v1", "") == ("ws://mac.local:8765/v1/realtime", False)
    assert build_url("http://mac.local:8765/v1/", "")[0] == "ws://mac.local:8765/v1/realtime"


def test_realtime_session_shapes():
    s = session_config("i", "marin", open_listening=False, pause_seconds=1.6, speak=False, with_tools=True)
    assert s["type"] == "realtime" and s["output_modalities"] == ["text"]
    assert s["audio"]["input"]["turn_detection"] is None  # push to talk commits manually
    assert s["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 24000}
    assert s["tools"][0]["name"] == "search_documents"
    o = session_config("i", "", open_listening=True, pause_seconds=2.0, speak=True, with_tools=False)
    assert o["audio"]["input"]["turn_detection"]["silence_duration_ms"] == 2000
    assert "voice" not in o["audio"]["output"]  # a local server keeps its own voice
    assert "tools" not in o


def test_local_server_keeps_pause_detection_in_push_to_talk():
    s = session_config("i", "", open_listening=False, pause_seconds=1.6, speak=True, with_tools=False, server_vad=True)
    assert s["audio"]["input"]["turn_detection"]["type"] == "server_vad"
    assert s["audio"]["input"]["turn_detection"]["silence_duration_ms"] == 600


def test_addressed_question_finds_the_name_and_strips_it():
    from instructional_assistant.answers import addressed_question

    assert addressed_question("Saya, what is a device name?", "Saya") == "what is a device name?"
    assert addressed_question("hey sia what does the error LED mean", "Saya, Sia") == "what does the error LED mean"
    assert addressed_question("Now open the device configuration.", "Saya") is None
    assert addressed_question("This is a Sayanora example", "Saya") is None  # whole words only


def test_context_goes_before_the_question():
    from instructional_assistant.answers import CONTEXT_INTRO, build_request

    _system, messages = build_request("profile", "what does that mean?", [], False, "We set the IP address.")
    content = messages[0]["content"]
    assert content.startswith(CONTEXT_INTRO)
    assert content.index("We set the IP address.") < content.index("what does that mean?")
