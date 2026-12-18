import sys
import types
from unittest import TestCase
from unittest.mock import Mock, patch

from src.pipelines.voice_pipeline import _create_voice_encoder


class VoicePipelineTests(TestCase):
    def _fake_encoder(self, constructor):
        module_name = "_fake_voice_encoder_module"
        encoder_module = types.ModuleType(module_name)
        encoder_module.torch = types.SimpleNamespace(load=Mock())
        sys.modules[module_name] = encoder_module
        self.addCleanup(sys.modules.pop, module_name, None)

        class FakeVoiceEncoder:
            __module__ = module_name

            def __init__(self):
                constructor(encoder_module)

        return FakeVoiceEncoder, encoder_module

    def test_loads_trusted_checkpoint_with_weights_only_disabled(self):
        def construct(module):
            module.torch.load("pretrained.pt", map_location="cpu")

        encoder_class, encoder_module = self._fake_encoder(construct)
        original_torch = encoder_module.torch

        with patch("src.pipelines.voice_pipeline.inspect.signature") as signature:
            signature.return_value.parameters = {"weights_only": object()}
            encoder = _create_voice_encoder(encoder_class)

        self.assertIsInstance(encoder, encoder_class)
        encoder_module.torch.load.assert_called_once_with(
            "pretrained.pt",
            map_location="cpu",
            weights_only=False,
        )
        self.assertIs(encoder_module.torch, original_torch)

    def test_restores_encoder_torch_module_when_loading_fails(self):
        def fail(_module):
            raise RuntimeError("load failed")

        encoder_class, encoder_module = self._fake_encoder(fail)
        original_torch = encoder_module.torch

        with patch("src.pipelines.voice_pipeline.inspect.signature") as signature:
            signature.return_value.parameters = {"weights_only": object()}
            with self.assertRaisesRegex(RuntimeError, "load failed"):
                _create_voice_encoder(encoder_class)

        self.assertIs(encoder_module.torch, original_torch)
