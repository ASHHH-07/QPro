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
