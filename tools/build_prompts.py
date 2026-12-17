"""Rebuild the offline voice packs. See TECHNICAL_GUIDE.md for the model files."""

import ctypes as ct
import hashlib
import json
import wave
from pathlib import Path

import espeakng_loader
import numpy as np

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
        "Please go to counter",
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
        "कृपया काउंटर",
        "पर जाएँ।",
    ],
    "ml": [
        "ടിക്കറ്റ് നമ്പർ", "പൂജ്യം", "ഒന്ന്", "രണ്ട്", "മൂന്ന്", "നാല്", "അഞ്ച്",
        "ആറ്", "ഏഴ്", "എട്ട്", "ഒൻപത്",
        "കൗണ്ടർ ഒന്നിലേക്ക് പോകുക.", "കൗണ്ടർ രണ്ടിലേക്ക് പോകുക.",
        "കൗണ്ടർ നമ്പർ", "ലേക്ക് പോകുക.",
    ],
    "ta": [
        "டிக்கெட் எண்", "பூஜ்ஜியம்", "ஒன்று", "இரண்டு", "மூன்று", "நான்கு",
        "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது",
        "கவுண்டர் ஒன்றுக்குச் செல்லவும்.", "கவுண்டர் இரண்டுக்குச் செல்லவும்.",
        "கவுண்டர் எண்", "க்குச் செல்லவும்.",
    ],
    "kn": [
        "ಟಿಕೆಟ್ ಸಂಖ್ಯೆ", "ಸೊನ್ನೆ", "ಒಂದು", "ಎರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ಐದು",
        "ಆರು", "ಏಳು", "ಎಂಟು", "ಒಂಬತ್ತು",
        "ಕೌಂಟರ್ ಒಂದಕ್ಕೆ ಹೋಗಿ.", "ಕೌಂಟರ್ ಎರಡಕ್ಕೆ ಹೋಗಿ.",
        "ಕೌಂಟರ್ ಸಂಖ್ಯೆ", "ಕ್ಕೆ ಹೋಗಿ.",
    ],
    "te": [
        "టికెట్ నంబర్", "సున్నా", "ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు",
        "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది",
        "ఒకటో కౌంటర్‌కు వెళ్లండి.", "రెండో కౌంటర్‌కు వెళ్లండి.",
        "కౌంటర్ నంబర్", "వద్దకు వెళ్లండి.",
    ],
    "mr": [
        "तिकीट क्रमांक", "शून्य", "एक", "दोन", "तीन", "चार", "पाच",
        "सहा", "सात", "आठ", "नऊ",
        "कृपया काउंटर क्रमांक एकवर जा.", "कृपया काउंटर क्रमांक दोनवर जा.",
        "कृपया काउंटर क्रमांक", "वर जा.",
    ],
    "bn": [
        "টিকিট নম্বর", "শূন্য", "এক", "দুই", "তিন", "চার", "পাঁচ",
        "ছয়", "সাত", "আট", "নয়",
        "এক নম্বর কাউন্টারে যান।", "দুই নম্বর কাউন্টারে যান।",
        "অনুগ্রহ করে", "নম্বর কাউন্টারে যান।",
    ],
    "fr": [
        "Ticket numéro", "zéro", "un", "deux", "trois", "quatre", "cinq", "six",
        "sept", "huit", "neuf", "Veuillez vous rendre au guichet un.",
        "Veuillez vous rendre au guichet deux.", "Veuillez vous rendre au guichet",
    ],
    "de": [
        "Wartenummer", "null", "eins", "zwei", "drei", "vier", "fünf", "sechs",
        "sieben", "acht", "neun", "Bitte gehen Sie zu Schalter eins.",
        "Bitte gehen Sie zu Schalter zwei.", "Bitte gehen Sie zu Schalter",
    ],
    "es": [
        "Turno número", "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis",
        "siete", "ocho", "nueve", "Pase a la ventanilla uno.",
        "Pase a la ventanilla dos.", "Pase a la ventanilla",
    ],
    "pt": [
        "Senha número", "zero", "um", "dois", "três", "quatro", "cinco", "seis",
        "sete", "oito", "nove", "Dirija-se ao balcão um.",
        "Dirija-se ao balcão dois.", "Dirija-se ao balcão",
    ],
    "it": [
        "Biglietto numero", "zero", "uno", "due", "tre", "quattro", "cinque", "sei",
        "sette", "otto", "nove", "Si presenti allo sportello uno.",
        "Si presenti allo sportello due.", "Si presenti allo sportello",
    ],
    "ar": [
        "تَذْكِرَة رَقْم", "صِفْر", "وَاحِد", "اِثْنَان", "ثَلَاثَة", "أَرْبَعَة", "خَمْسَة",
        "سِتَّة", "سَبْعَة", "ثَمَانِيَة", "تِسْعَة", "يُرْجَى التَّوَجُّه إِلَى الشُّبَّاك رَقْم وَاحِد.",
        "يُرْجَى التَّوَجُّه إِلَى الشُّبَّاك رَقْم اِثْنَيْن.", "يُرْجَى التَّوَجُّه إِلَى الشُّبَّاك رَقْم",
    ],
}


# Digit clips are recorded after the ticket label. Clean cuts in this context
# avoid the false starts produced by synthesizing one short word in isolation.
# Each row gives the label source, then the splice times in centiseconds
# for zero through nine, directions 1 and 2, and the generic direction parts.
VOICES = {
    "en": ("af_heart", 12, [123, 129, 133, 128, 126, 125, 125, 127, 133, 128, 128, 127, 127]),
    "hi": ("hf_alpha", 2, [159, 165, 169, 162, 161, 168, 159, 159, 168, 162, 180, 189, 169, 169]),
    "es": ("ef_dora", 11, [108, 120, 110, 119, 118, 107, 111, 111, 122, 124, 120, 119, 119]),
    "fr": ("ff_siwis", 11, [125, 144, 140, 136, 131, 119, 120, 120, 124, 131, 143, 146, 146]),
    "it": ("if_sara", 4, [134, 133, 137, 135, 136, 133, 131, 138, 133, 134, 123, 123, 122]),
    "pt": ("pf_dora", 4, [105, 109, 104, 109, 114, 100, 107, 103, 110, 110, 111, 108, 108]),
}


def master(raw, rate):
    """Level active speech, retain soft consonants and taper both cut points."""
    samples = np.asarray(raw, dtype=np.float64)
    samples -= samples.mean()
    window = rate // 200
    frames = samples[: len(samples) // window * window].reshape(-1, window)
    energy = np.sqrt(np.mean(frames**2, axis=1))
    active = np.flatnonzero(energy > energy.max() * 0.015)
    if not len(active):
        raise ValueError("Silent prompt")
    left = max(0, (active[0] - 4) * window)
    right = (active[-1] + 10) * window
    samples = samples[left:right].copy()
    if len(samples) < rate * 0.12:
        raise ValueError("Prompt too short")
    edge = np.linspace(0, 1, window)
    samples[:window] *= edge
    samples[-window:] *= edge[::-1]
    level = np.sqrt(np.mean(energy[energy > energy.max() * 0.075] ** 2))
    samples *= 0.135 / level
    # A soft peak limit leaves headroom for browser resampling.
    return np.int16(29000 * np.tanh(samples / 0.88))


def save_pack(lang, clips, rate):
    offsets = [0]
    with wave.open(str(ASSETS / f"{lang}.wav"), "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", "NONE"))
        for raw in clips:
            out.writeframes(master(raw, rate).astype("<i2").tobytes())
            offsets.append(out.tell() / rate)
    (ASSETS / f"{lang}.json").write_text(json.dumps(offsets) + "\n", encoding="utf-8")


def split_clips(lang, lines):
    _, source, cuts = VOICES[lang]
    assert len(lines) == len(cuts) == len(PROMPTS[lang]) - 1
    clips = [lines[source - 1][: cuts[source - 1] * 240]] + [
        line[cut * 240 :] for line, cut in zip(lines, cuts, strict=True)
    ]

    # Use the final word of direction one if the isolated word has an extra onset.
    if lang in ("pt", "it"):
        clips[2] = lines[10][(220 if lang == "pt" else 281) * 240 :]
    if lang == "hi":
        # Keep the rising intonation in the introduction and remove trailing breaths.
        clips[4] = clips[4][: (207 - cuts[3]) * 240]
    return clips


def phoneme(lib, lang, label):
    x = lib.espeak_TextToPhonemes(ct.byref(ct.c_char_p(label.encode())), 1, 2).decode()
    if lang == "en":
        for orig, repl in [
            ("aɪ", "I"),
            ("aʊ", "W"),
            ("eɪ", "A"),
            ("oʊ", "O"),
            ("ɚ", "əɹ"),
            ("ː", ""),
            ("ˌʌ", "ˈʌ"),
        ]:
            x = x.replace(orig, repl)
    if lang == "hi":
        x = x.replace("ɟˈaːj", "ɟˈaːẽː").replace("cʰˈʌh", "cʰˈɛː")
    return x


def neural_pack(lang, library, root, session, vocab):
    voice = VOICES[lang][0]
    styles = np.fromfile(root / (voice + ".bin"), np.float32).reshape(-1, 256)

    def synth(text, speed):
        ids = np.array([[0] + [vocab[c] for c in text] + [0]], np.int64)
        style = styles[len(text) : len(text) + 1]
        params = dict(input_ids=ids, style=style, speed=np.array([speed], np.float32))
        return session.run(None, params)[0][0]

    p = [phoneme(library, lang, label) for label in PROMPTS[lang]]
    speed = 0.92 if lang in ("en", "hi") else 0.88
    lines = [synth(p[0] + "... " + phrase + ".", speed) for phrase in p[1:]]
    clips = split_clips(lang, lines)
    if lang == "hi":
        phrase = synth(p[0] + ". " + p[3] + ", " + p[5] + ". " + p[12] + ".", 0.95)
        clips[0] = phrase[: 144 * 240]
        clips[3] = phrase[146 * 240 : 185 * 240]
        clips[5] = phrase[189 * 240 : 235 * 240]
    save_pack(lang, clips, 24000)


def build(root):
    import onnxruntime as ort

    # The splice times depend on the specific model, vocabulary and voice files.
    manifest = Path(__file__).with_name("voice-assets.sha256")
    for entry in manifest.read_text(encoding="ascii").splitlines():
        expected, name = entry.split()
        with (root / name).open("rb") as asset:
            if hashlib.file_digest(asset, "sha256").hexdigest() != expected:
                raise ValueError(f"Unexpected voice asset {name}. Check TECHNICAL_GUIDE.md.")
    vocab = json.loads((root / "kokoro.json").read_text(encoding="utf8"))["vocab"]
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    session = ort.InferenceSession(
        str(root / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
    )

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
    library.espeak_TextToPhonemes.restype = ct.c_char_p
    library.espeak_SetParameter(1, 143, 0)
    library.espeak_SetParameter(2, 75, 0)
    ASSETS.mkdir(exist_ok=True)
    try:
        for language, prompts in PROMPTS.items():
            code = {"en": "en-us", "pt": "pt-br"}.get(language, language)
            if library.espeak_SetVoiceByName(code.encode()) != 0:
                raise RuntimeError(f"Missing {language} voice")
            if language in VOICES:
                neural_pack(language, library, root, session, vocab)
                continue
            clips = []
            for prompt in prompts:
                samples.clear()
                text = prompt.encode()
                result = library.espeak_Synth(text, len(text) + 1, 0, 1, 0, 1, None, None)
                if result or not samples:
                    raise RuntimeError(f"Could not synthesize {language} prompt")
                audio = np.frombuffer(bytes(samples), dtype="<i2")
                # Soften harsh high frequencies in the eSpeak NG voices.
                clips.append(np.convolve(audio, [0.18, 0.64, 0.18], mode="same"))
            save_pack(language, clips, rate)
    finally:
        library.espeak_Terminate()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path(".venv/voice-data"))
    build(parser.parse_args().models)
