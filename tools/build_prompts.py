"""Regenerate the optional room audio assets using espeakng-loader==0.2.4."""

import ctypes as ct
import json
import wave
from pathlib import Path

import espeakng_loader

ASSETS = Path(__file__).resolve().parents[1] / "your_turn" / "static" / "audio"
PROMPTS = {
    "en": [
        "Ticket number",
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "Please go to counter one.",
        "Please go to counter two.",
    ],
    "hi": [
        "टिकट नंबर",
        "शून्य",
        "एक",
        "दो",
        "तीन",
        "चार",
        "पाँच",
        "छह",
        "सात",
        "आठ",
        "नौ",
        "कृपया काउंटर एक पर जाएँ।",
        "कृपया काउंटर दो पर जाएँ।",
    ],
}


def build():
    library = espeakng_loader.load_library()
    data = espeakng_loader.get_data_path().encode()
    # Synchronous output mode, signed 16-bit mono PCM.
    rate = library.espeak_Initialize(2, 0, data, 0x8000)
    if rate <= 0:
        raise RuntimeError("eSpeak NG initialization failed")
    samples = bytearray()

    @ct.CFUNCTYPE(ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p)
    def collect(buffer, count, events):
        if buffer and count:
            samples.extend(ct.string_at(buffer, count * 2))
        return 0

    library.espeak_SetSynthCallback(collect)
    library.espeak_SetParameter(1, 148, 0)  # Words per minute
    ASSETS.mkdir(exist_ok=True)
    for language, prompts in PROMPTS.items():
        if library.espeak_SetVoiceByName(language.encode()) != 0:
            raise RuntimeError(f"Missing {language} voice")
        offsets = [0]
        with wave.open(str(ASSETS / f"{language}.wav"), "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", "NONE"))
            for prompt in prompts:
                samples.clear()
                text = prompt.encode()
                result = library.espeak_Synth(
                    text, len(text) + 1, 0, 1, 0, 1, None, None
                )
                if result or not samples:
                    raise RuntimeError(f"Could not synthesize {language} prompt")
                output.writeframes(samples)
                offsets.append(output.tell() / rate)
        (ASSETS / f"{language}.json").write_text(
            json.dumps(offsets) + "\n", encoding="utf-8"
        )
    library.espeak_Terminate()


if __name__ == "__main__":
    build()
