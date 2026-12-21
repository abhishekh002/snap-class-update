"""Regression checks for speech content, output levels, and the offline player."""

import base64
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import wave

import numpy as np

from src.components import speech_audio, studio_voice, tts_player


def make_wave(samples):
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(np.array(samples, dtype="<i2").tobytes())
    return output.getvalue()


def read_wave(data):
    with wave.open(BytesIO(data)) as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")


class SpeechTextTests(TestCase):
    def test_study_notes_and_math(self):
        source = "### Sampling\n- **Rate** $f_s$ is $2 \\times 150 = 300$ Hz.\nSee [notes](https://example.org/)."
        self.assertEqual(
            tts_player._speech_text(source),
            "Sampling. Rate f s is 2 times 150 equals 300 hertz. See notes.",
        )
        self.assertEqual(
            tts_player._speech_text(r"$$x^2 + \frac{1}{2} \leq \sqrt{9}$$"),
            "x squared plus 1 over 2 less than or equal to square root of 9",
        )

    def test_fenced_code_and_unicode(self):
        source = "First\n~~~python\nprint(15)\n~~~\nNext café."
        self.assertEqual(tts_player._speech_text(source), "First. See the code block on screen. Next café.")
        self.assertEqual(tts_player._split_speech_text("  "), [])

    def test_sentence_boundaries_and_long_words(self):
        sentence = "This is one sentence. "
        source = sentence * 20
        chunks = tts_player._split_speech_text(source)
        self.assertEqual(" ".join(chunks), source.strip())
        self.assertTrue(all(line.endswith(".") for line in chunks))
        token = "A" * 700
        parts = tts_player._split_speech_text(token)
        self.assertTrue(all(0 < len(p) <= tts_player.MAX_SPEECH_CHUNK_CHARS for p in parts))
        self.assertEqual("".join(parts), token)

    @patch.object(studio_voice, "available", return_value=True)
    @patch.object(studio_voice, "warm_up")
    def test_untrusted_answer_is_data_only(self, warm_up, _available):
        source = 'Hi "</script>" & more ✓'
        with patch.object(tts_player, "_PLAYER") as player, patch.object(tts_player, "st") as st:
            st.session_state = {}
            tts_player.render_tts_player.__wrapped__(source, "sample", studio=True)
        args = player.call_args.kwargs
        warm_up.assert_called_once_with()
        self.assertTrue(args["data"]["preferClip"])
        self.assertEqual(args["data"]["chunks"], [source])
        self.assertIsNone(args["data"]["clip"])
        self.assertNotIn(source, args["key"])

    def test_short_first_passage_keeps_the_full_answer(self):
        answer = "A short opening. " + "This is a whole sentence. " * 20
        parts = tts_player._split_speech_text(answer, conversational=True)
        self.assertLessEqual(len(parts[0]), tts_player.FIRST_PASSAGE_CHARS)
        self.assertEqual(" ".join(parts), answer.strip())
        self.assertTrue(all(p.endswith(".") for p in parts))


class SpeechAudioTests(TestCase):
    @patch.object(studio_voice, "available", return_value=True)
    @patch.object(studio_voice, "narrate")
    @patch.object(speech_audio.subprocess, "run")
    def test_studio_prepares_one_passage_at_a_time(self, run, narrate, _available):
        narrate.return_value = make_wave([1700, -1700] * 32)
        chunks = ["Introduction.", "A worked example.", "Conclusion."]
        clip = speech_audio.requested_clip(chunks, {"start": 1, "token": 17}, studio=True)
        narrate.assert_called_once_with("A worked example.")
        run.assert_not_called()
        self.assertEqual((clip["token"], clip["end"]), (17, 2))
        self.assertTrue(base64.b64decode(clip["wav"]).startswith(b"RIFF"))

    @patch.object(studio_voice, "_engine")
    def test_questions_pause_and_formulas_use_a_slower_pace(self, engine):
        generate = engine.return_value.generate
        generate.return_value = SimpleNamespace(samples=[0.2, -0.1], sample_rate=22050)
        data = studio_voice.narrate("What happens next? The answer is 42.")
        self.assertEqual(generate.call_count, 2)
        self.assertGreater(generate.call_args_list[0].kwargs["speed"], generate.call_args_list[1].kwargs["speed"])
        samples = read_wave(data)
        self.assertGreater(len(samples), 8000)
        self.assertEqual(np.count_nonzero(samples), 4)

    @patch.object(studio_voice, "available", return_value=True)
    @patch.object(studio_voice, "narrate", return_value=None)
    @patch.object(speech_audio, "STUDIO_SPEECH_COMMAND", ["studio-voice"])
    @patch.object(speech_audio, "SPEECH_COMMAND", ["reader-voice"])
    @patch.object(speech_audio.subprocess, "run")
    def test_studio_fallback_does_not_change_reader(self, run, narrate, _available):
        run.return_value = SimpleNamespace(stdout=make_wave([200, -200] * 5))
        for studio, command in [(True, "studio-voice"), (False, "reader-voice")]:
            speech_audio.requested_clip(["Hello"], {"start": 0, "token": 5}, studio=studio)
            self.assertEqual(run.call_args.args, ([command],))
        narrate.assert_called_once_with("Hello")

    @patch.object(speech_audio.sys, "platform", "linux")
    @patch.object(speech_audio.shutil, "which", return_value="/usr/bin/espeak-ng")
    def test_linux_studio_uses_female_variant(self, _which):
        self.assertIn("en-us+f3", speech_audio._speech_command(studio=True))
        self.assertNotIn("-v", speech_audio._speech_command())

    def test_quiet_audio_lifted_without_clipping_peaks(self):
        wave_data = make_wave([1600, -1600] * 200 + [32767, -32768, 0])
        samples = read_wave(speech_audio._level_speech(wave_data))
        self.assertEqual(len(samples), 403)
        self.assertGreater(samples[0], 1600)
        self.assertLess(np.abs(samples.astype(int)).max(), 32000)
        self.assertEqual(samples[-1], 0)

    @patch.object(speech_audio, "SPEECH_COMMAND", ["speech"])
    @patch.object(speech_audio.subprocess, "run")
    def test_only_requested_server_text_is_sent_via_stdin(self, run):
        run.return_value = SimpleNamespace(stdout=make_wave([100, -100] * 5))
        chunks = ["skip", "Café $()", "Final."] + ["word"] * 10
        result = speech_audio.requested_clip(chunks, {"start": 1, "token": 42, "text": "ignored"})
        end = 1 + speech_audio.CHUNKS_PER_CLIP
        self.assertEqual(result["end"], end)
        self.assertEqual(result["token"], 42)
        self.assertEqual(run.call_args.args, (["speech"],))
        self.assertEqual(run.call_args.kwargs["input"], " ".join(chunks[1:end]).encode())
        self.assertTrue(base64.b64decode(result["wav"]).startswith(b"RIFF"))

    @patch.object(speech_audio, "SPEECH_COMMAND", ["speech"])
    @patch.object(speech_audio.subprocess, "run")
    def test_invalid_and_failed_requests(self, run):
        for index in [-1, None, True, 2, "0"]:
            self.assertIsNone(speech_audio.requested_clip(["Text"], {"start": index, "token": 1}))
        run.assert_not_called()
        run.return_value = SimpleNamespace(stdout=b"")
        result = speech_audio.requested_clip(["Text"], {"start": 0, "token": 7})
        self.assertIsNone(result["wav"])
