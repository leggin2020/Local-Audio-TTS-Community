"""The nine languages: names, example texts and the sentence to read when cloning a voice."""

LANGUAGES = [
    {
        "code": "en",
        "name": "English",
        "native": "English",
        "samples": [
            "This voice is being created right here on my computer, with no internet connection at all.",
            "My train leaves at 8:45 tomorrow morning, and the ticket cost just $12.50.",
        ],
        "readingPrompt": "Early in the morning, the market fills with people looking for fresh bread, "
        "ripe fruit and a good conversation.",
    },
    {
        "code": "es",
        "name": "Spanish",
        "native": "Español",
        "samples": [
            "Esta voz se crea aquí mismo, en mi computadora, sin ninguna conexión a internet.",
            "La reunión empieza el 3 de mayo a las 10:30 y la entrada cuesta 250 pesos.",
        ],
        "readingPrompt": "Muy temprano por la mañana, el mercado se llena de gente que busca pan fresco, "
        "fruta madura y una buena conversación.",
    },
    {
        "code": "fr",
        "name": "French",
        "native": "Français",
        "samples": [
            "Cette voix est créée ici même, sur mon ordinateur, sans aucune connexion à internet.",
            "Le train part demain matin à 8 h 45 et le billet coûte 12 euros.",
        ],
        "readingPrompt": "Tôt le matin, le marché se remplit de gens qui cherchent du pain frais, "
        "des fruits mûrs et une bonne conversation.",
    },
    {
        "code": "de",
        "name": "German",
        "native": "Deutsch",
        "samples": [
            "Diese Stimme entsteht direkt hier auf meinem Computer, ganz ohne Verbindung zum Internet.",
            "Der Zug fährt morgen früh um 8:45 Uhr ab, und die Fahrkarte kostet nur 12 Euro.",
        ],
        "readingPrompt": "Früh am Morgen füllt sich der Markt mit Menschen, die frisches Brot, reifes Obst "
        "und ein gutes Gespräch suchen.",
    },
    {
        "code": "it",
        "name": "Italian",
        "native": "Italiano",
        "samples": [
            "Questa voce nasce proprio qui, sul mio computer, senza alcuna connessione a internet.",
            "Il treno parte domani mattina alle 8:45 e il biglietto costa solo 12 euro.",
        ],
        "readingPrompt": "La mattina presto il mercato si riempie di persone che cercano pane fresco, "
        "frutta matura e una bella conversazione.",
    },
    {
        "code": "pt",
        "name": "Portuguese",
        "native": "Português",
        "samples": [
            "Esta voz é criada aqui mesmo, no meu computador, sem nenhuma conexão com a internet.",
            "O trem sai amanhã de manhã às 8:45 e a passagem custa apenas 12 reais.",
        ],
        "readingPrompt": "De manhã cedo, o mercado se enche de pessoas que procuram pão fresco, "
        "frutas maduras e uma boa conversa.",
    },
    {
        "code": "ja",
        "name": "Japanese",
        "native": "日本語",
        "samples": [
            "この音声は、インターネットに接続しないで、私のパソコンの中で作られています。",
            "電車は明日の朝8時45分に出発します。切符は1200円です。",
        ],
        "readingPrompt": "朝早く、市場は焼きたてのパンや熟した果物を探す人たちでいっぱいになります。",
    },
    {
        "code": "ko",
        "name": "Korean",
        "native": "한국어",
        "samples": [
            "이 목소리는 인터넷 연결 없이 바로 제 컴퓨터에서 만들어지고 있습니다.",
            "기차는 내일 아침 8시 45분에 출발하고 표는 12000원입니다.",
        ],
        "readingPrompt": "이른 아침이면 시장은 갓 구운 빵과 잘 익은 과일을 찾는 사람들로 가득 찹니다.",
    },
    {
        "code": "zh",
        "name": "Chinese",
        "native": "中文",
        "samples": [
            "这段声音就在我的电脑上生成，完全不需要连接互联网。",
            "火车明天早上8点45分出发，车票只要12块钱。",
        ],
        "readingPrompt": "清晨，市场里挤满了人，大家都在寻找新鲜的面包、成熟的水果和愉快的聊天。",
    },
]
CODES = [language["code"] for language in LANGUAGES]

# What a voice says to make the clip of each of its moods: some 5 seconds, with ups and downs.
MOOD_TEXT = {
    "en": "What a joy to see you here! I thought you weren't coming, and look at this surprise.",
    "es": "¡Qué alegría verte por aquí! Pensé que ya no venías, y mira qué sorpresa.",
    "fr": "Quelle joie de te voir ici ! Je pensais que tu ne viendrais plus, et quelle surprise.",
    "de": "Wie schön, dich hier zu sehen! Ich dachte, du kommst nicht mehr, und dann diese Überraschung.",
    "it": "Che gioia vederti qui! Pensavo che non venissi più, e guarda che sorpresa.",
    "pt": "Que alegria ver você por aqui! Achei que não vinha mais, e olha que surpresa.",
    "ja": "ここで会えてうれしいです！もう来ないと思っていたので、本当にびっくりしました。",
    "ko": "여기서 만나서 정말 반가워요! 안 오는 줄 알았는데, 이렇게 놀라게 하네요.",
    "zh": "在这里见到你真高兴！我以为你不来了，真是一个大惊喜。",
}

_FEMALE = {
    "amelia", "lucia", "carmen", "camille", "chloe", "lena", "giulia",
    "beatriz", "haruka", "minji", "mei",
}  # fmt: skip


def builtin_voices(voices):
    """The runtime's own voice list ({name: {"language", ...}}) as the interface shows it."""
    listed = [
        {
            "id": name,
            "name": name.capitalize(),
            "language": info["language"],
            "gender": "female" if name in _FEMALE else "male",
        }
        for name, info in voices.items()
    ]
    return sorted(listed, key=lambda voice: CODES.index(voice["language"]))
