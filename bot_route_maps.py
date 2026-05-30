from typing import Dict, Optional, Tuple


REPLY_BTN = {
    "🌍 все города": "all",
    "🌍 all active cities": "all",
    "🌅 брифинг": "morning_brief",
    "🌅 morning brief": "morning_brief",
    "⏱ окна": "trading_windows",
    "⏱ trading windows": "trading_windows",
    "💰 котировки": "odds",
    "🇷🇺 moscow": "msk",
    "🇮🇱 tel aviv": "tlv",
    "🇹🇷 istanbul": "ist",
    "🇬🇧 london": "lnd",
    "🇨🇳 shanghai": "sgh",
    "🇨🇳 shenzhen": "szx",
    "🇨🇳 chengdu": "ctu",
    "🇯🇵 tokyo": "tky",
    "🇰🇷 seoul": "seo",
    "🇰🇷 busan": "bus",
    "🇭🇰 hong kong": "hko",
    "🇹🇼 taipei": "tpe",
    "🇺🇸 nyc": "nyc",
    "🇺🇸 la": "la",
    "🇺🇸 seattle": "sea",
    "🇺🇸 austin": "aus",
    "🇺🇸 dallas": "dal",
    "🇺🇸 atlanta": "atl",
    "🇺🇸 houston": "hou",
    "🇺🇸 chicago": "chi",
    "🇺🇸 miami": "mia",
    "🇮🇹 milan": "mil",
    "🇩🇪 munich": "muc",
    "🇫🇷 paris": "par",
    "🇵🇱 warsaw": "war",
    "🇳🇱 amsterdam": "ams",
    "🇪🇸 madrid": "mad",
    "🇹🇷 ankara": "ank",
    "🇫🇮 helsinki": "hel",
    "🇳🇿 wellington": "wel",
    "🇦🇪 dubai": "dxb",
    "🇸🇬 singapore": "sin",
    "🇹🇭 bangkok": "bkk",
    "🇮🇹 rome": "rom",
    "🇩🇪 berlin": "ber",
    "🇺🇸 denver": "den",
    "🇲🇽 mexico city": "mex",
    "🇨🇳 beijing": "bjs",
    "🇦🇷 buenos aires": "bue",
    "🇲🇾 kuala lumpur": "kul",
    "🇵🇭 manila": "mnl",
    "🇸🇦 jeddah": "jed",
    "🇮🇳 lucknow": "lko",
    "🇨🇳 wuhan": "wuh",
    "🇺🇸 san francisco": "sfo",
    "🇨🇳 chongqing": "ckg",
    "🇧🇷 sao paulo": "sao",
    "🇵🇰 karachi": "khi",
    "🇨🇦 toronto": "tor",
    "📊 анализ": "all",
    "📊 статистика": "stats",
    "📈 решения": "performance",
    "🔮 завтра": "tomorrow",
    "🌙 ночь париж": "parnight",
    "🌙 paris night": "parnight",
    "🔄 обновить": "menu",
    "➖ скрыть меню": "hide_menu",
}

COMMAND_TO_ICAO = {
    "msk": "UUWW", "moscow": "UUWW",
    "tlv": "LLBG", "telaviv": "LLBG",
    "ist": "LTFM", "istanbul": "LTFM",
    "lnd": "EGLC", "london": "EGLC",
    "sgh": "ZSPD", "shanghai": "ZSPD",
    "szx": "ZGSZ", "shenzhen": "ZGSZ", "senzhen": "ZGSZ", "zgsz": "ZGSZ",
    "ctu": "ZUUU", "chengdu": "ZUUU", "zuuu": "ZUUU",
    "tky": "RJTT", "tokyo": "RJTT",
    "seo": "RKSI", "seoul": "RKSI", "rksi": "RKSI",
    "bus": "RKPK", "busan": "RKPK",
    "hko": "HKO", "hkg": "HKO", "hongkong": "HKO", "hong-kong": "HKO",
    "tpe": "RCSS", "taipei": "RCSS", "songshan": "RCSS", "rcss": "RCSS",
    "nyc": "KLGA", "newyork": "KLGA", "new-york": "KLGA", "newyorkcity": "KLGA", "new-york-city": "KLGA", "klga": "KLGA",
    "la": "KLAX", "lax": "KLAX", "losangeles": "KLAX", "los-angeles": "KLAX", "klax": "KLAX",
    "sea": "KSEA", "seattle": "KSEA", "seatac": "KSEA", "sea-tac": "KSEA", "ksea": "KSEA",
    "aus": "KAUS", "austin": "KAUS", "kaus": "KAUS",
    "dal": "KDAL", "dallas": "KDAL", "lovefield": "KDAL", "love-field": "KDAL", "kdal": "KDAL",
    "atl": "KATL", "atlanta": "KATL", "katl": "KATL",
    "hou": "KHOU", "houston": "KHOU", "hobby": "KHOU", "khou": "KHOU",
    "chi": "KORD", "chicago": "KORD", "ohare": "KORD", "o-hare": "KORD", "kord": "KORD",
    "mia": "KMIA", "miami": "KMIA", "kmia": "KMIA",
    "mil": "LIMC", "milan": "LIMC", "malpensa": "LIMC", "limc": "LIMC",
    "muc": "EDDM", "munich": "EDDM",
    "par": "LFPB", "paris": "LFPB", "lfpb": "LFPB",
    "war": "EPWA", "warsaw": "EPWA",
    "ams": "EHAM", "amsterdam": "EHAM",
    "mad": "LEMD", "madrid": "LEMD",
    "ank": "LTAC", "ankara": "LTAC", "ltac": "LTAC",
    "hel": "EFHK", "helsinki": "EFHK",
    "wel": "NZWN", "wellington": "NZWN", "nzwn": "NZWN",
    "dxb": "OMDB", "dubai": "OMDB", "omdb": "OMDB",
    "sin": "WSSS", "singapore": "WSSS", "wsss": "WSSS",
    "bkk": "VTBS", "bangkok": "VTBS", "vtbs": "VTBS",
    "rom": "LIRF", "rome": "LIRF", "lirf": "LIRF",
    "ber": "EDDB", "berlin": "EDDB", "eddb": "EDDB",
    "den": "KBKF", "denver": "KBKF", "kbkf": "KBKF", "kden": "KBKF",
    "mex": "MMMX", "mexicocity": "MMMX", "mexico-city": "MMMX", "mmmx": "MMMX",
    "bjs": "ZBAA", "beijing": "ZBAA", "zbaa": "ZBAA",
    "bue": "SAEZ", "buenosaires": "SAEZ", "buenos-aires": "SAEZ", "saez": "SAEZ",
    "kul": "WMKK", "kualalumpur": "WMKK", "kuala-lumpur": "WMKK", "wmkk": "WMKK",
    "mnl": "RPLL", "manila": "RPLL", "rpll": "RPLL",
    "jed": "OEJN", "jeddah": "OEJN", "oejn": "OEJN",
    "lko": "VILK", "lucknow": "VILK", "vilk": "VILK",
    "wuh": "ZHHH", "wuhan": "ZHHH", "zhhh": "ZHHH",
    "sfo": "KSFO", "sanfrancisco": "KSFO", "san-francisco": "KSFO", "ksfo": "KSFO",
    "ckg": "ZUCK", "chongqing": "ZUCK", "zuck": "ZUCK",
    "sao": "SBGR", "saopaulo": "SBGR", "sao-paulo": "SBGR", "sbgr": "SBGR",
    "khi": "OPKC", "karachi": "OPKC", "opkc": "OPKC",
    "tor": "CYYZ", "toronto": "CYYZ", "cyyz": "CYYZ",
}

TOMORROW_ERROR_LABELS = {
    "UUWW": "Moscow",
    "LLBG": "Tel Aviv",
    "LTFM": "Istanbul",
    "EGLC": "London",
    "ZSPD": "Shanghai",
    "ZGSZ": "Shenzhen",
    "ZUUU": "Chengdu",
    "RJTT": "Tokyo",
    "RKSI": "Seoul",
    "RKPK": "Busan",
    "HKO": "Hong Kong",
    "RCSS": "Taipei",
    "KLGA": "NYC",
    "KLAX": "Los Angeles",
    "KSEA": "Seattle",
    "KAUS": "Austin",
    "KDAL": "Dallas",
    "KATL": "Atlanta",
    "KHOU": "Houston",
    "KORD": "Chicago",
    "KMIA": "Miami",
    "LIMC": "Milan",
    "EDDM": "Munich",
    "LFPB": "Paris",
    "LFPG": "Paris CDG support",
    "EPWA": "Warsaw",
    "EHAM": "Amsterdam",
    "LEMD": "Madrid",
    "LTAC": "Ankara",
    "EFHK": "Helsinki",
    "NZWN": "Wellington",
    "OMDB": "Dubai",
    "WSSS": "Singapore",
    "VTBS": "Bangkok",
    "LIRF": "Rome",
    "EDDB": "Berlin",
    "KBKF": "Denver",
    "MMMX": "Mexico City",
    "ZBAA": "Beijing",
    "SAEZ": "Buenos Aires",
    "WMKK": "Kuala Lumpur",
    "RPLL": "Manila",
    "OEJN": "Jeddah",
    "VILK": "Lucknow",
    "ZHHH": "Wuhan",
    "KSFO": "San Francisco",
    "ZUCK": "Chongqing",
    "SBGR": "Sao Paulo",
    "OPKC": "Karachi",
    "CYYZ": "Toronto",
}


def build_city_callbacks(stations: Dict) -> Dict[str, str]:
    return {cfg["cmd"]: icao for icao, cfg in stations.items()}


def reply_button_action(text: str) -> Optional[str]:
    return REPLY_BTN.get(text.strip().lower())


def resolve_detailed_icao(token: str, stations: Dict, command_to_icao: Dict[str, str] = COMMAND_TO_ICAO) -> Optional[str]:
    if not token.startswith(("details_", "detail_", "signals_")):
        return None
    _, _, city_key = token.partition("_")
    city_callbacks = build_city_callbacks(stations)
    return city_callbacks.get(city_key) or command_to_icao.get(city_key)


def resolve_command_city_icao(cmd: str, clean_cmd: str, command_to_icao: Dict[str, str] = COMMAND_TO_ICAO) -> Optional[str]:
    if cmd.startswith("/") and clean_cmd in command_to_icao:
        return command_to_icao[clean_cmd]
    return None


def resolve_callback_city_icao(data: str, stations: Dict) -> Optional[str]:
    return build_city_callbacks(stations).get(data)


def resolve_callback_detailed_icao(data: str, stations: Dict, command_to_icao: Dict[str, str] = COMMAND_TO_ICAO) -> Optional[str]:
    if not str(data).startswith(("details_", "detail_", "signals_")):
        return None
    _, _, city_key = str(data).partition("_")
    city_callbacks = build_city_callbacks(stations)
    return city_callbacks.get(city_key) or command_to_icao.get(city_key)


def resolve_tomorrow_callback(data: str, stations: Dict, command_to_icao: Dict[str, str] = COMMAND_TO_ICAO) -> Optional[Tuple[str, str]]:
    if not str(data).startswith("tomorrow_"):
        return None
    _, _, city_key = str(data).partition("_")
    city_callbacks = build_city_callbacks(stations)
    icao = city_callbacks.get(city_key) or command_to_icao.get(city_key)
    if not icao:
        return None
    return icao, TOMORROW_ERROR_LABELS.get(icao, city_key)


def polymarket_compact_mode(text: str) -> bool:
    parts = text.strip().split()
    return not (len(parts) > 1 and parts[1].lower() in ("full", "all", "detail", "detailed"))
