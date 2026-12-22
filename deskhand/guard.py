"""Things Deskhand refuses whatever the model, the prompt or the permission mode says.

Trading: in a broker's, exchange's or wallet's program or page a model may look, move around and read. It may
never place, change or cancel an order or move money. That is the owner's rule; it is enforced here, on the
action itself, and the owner is not asked (an Allow clicked in passing must not place a trade).

This judges what the model does with the screen. It cannot judge a command that talks to a broker directly."""
import re

TRADING = re.compile(
    r"tradingview|metatrader|\bmt[45]\b|binance|coinbase|kraken|bybit|\bokx\b|kucoin|bitfinex|bitstamp|bitget|\bmexc\b|"
    r"gate\.io|deribit|hyperliquid|\bdydx\b|uniswap|metamask|phantom wallet|ledger live|trezor|crypto\.com|"
    r"gemini\.com|gemini (exchange|activetrader|trade)|bitpanda|revolut|"
    r"etoro|trading ?212|plus500|interactive brokers|trader workstation|\bibkr\b|thinkorswim|ninjatrader|ctrader|"
    r"robinhood|webull|degiro|freetrade|\boanda\b|forex\.com|saxo|capital\.com|pepperstone|hargreaves lansdown|"
    r"tastytrade|schwab|fidelity|e\*?trade|moomoo|tradestation|\big (trading|markets|index)\b|city index|cmc markets|"
    r"sierra chart|quantower|tradovate|topstep|rithmic|bookmap|dexscreener|jupiter exchange|pancakeswap", re.I)
ORDER = re.compile(
    r"\b(buy|sell|long|short|bid|ask|place|submit|confirm|order|trade|swap|convert|close (position|all|trade)|"
    r"cancel|modify|amend|withdraw|deposit|transfer|send|pay|approve|sign|execute|flatten|reverse|liquidate|"
    r"stake|unstake|borrow|repay|redeem|claim|bridge|one[- ]click|quick trade)\b", re.I)
AMOUNT = re.compile(r"\b(qty|quantity|amount|price|size|lots?|volume|units|shares|contracts|leverage|margin|stop|limit|"
                    r"take profit|tp|sl|trigger|slippage|address|recipient|memo)\b", re.I)
SEARCH = re.compile(r"search|symbol|ticker|find|filter|look ?up", re.I)
MOVING = {"up", "down", "left", "right", "page_up", "page_down", "home", "end", "esc", "escape", "tab"}
WHY = ("Refused: this is a trading program or page ({title}), where the owner allows looking and reading only. "
       "{what} Never place, change or cancel an order or move money, and do not look for another way to do it. "
       "If the task needs it, use done and say that the owner does this part themselves.")


def trading(title, extra=()) -> bool:
    title = title or ""
    return bool(TRADING.search(title)) or any(w.strip() and w.strip().lower() in title.lower() for w in extra)


def nameless(name) -> bool:
    """No name at all, or only icon glyphs (the Private Use Area): nothing says what the control does."""
    return not any(ch.isalnum() and not (0xE000 <= ord(ch) <= 0xF8FF or 0xF0000 <= ord(ch)) for ch in name or "")


def _at(items, x, y):
    """The listed control at a point: the smallest one whose box holds it."""
    best = None
    for it in items:
        b = it.get("box")
        if b and b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3] and (best is None or b[2] * b[3] < best["box"][2] * best["box"][3]):
            best = it
    return best


def refuse(name, args, view, title=None, extra=()) -> str:
    """"" when the action may be done. `view`: the controls of the window in front as last listed (or None);
    `title`: the window that has the keyboard, when that is known better than from the list."""
    title = title if title is not None else (view or {}).get("title", "")
    if not trading(title, extra):
        return ""
    items = (view or {}).get("items", [])

    def no(what):
        return WHY.format(title=title[:60], what=what)
    if name in ("drag", "right_click", "double_click"):
        return no("Dragging, right-clicking and double-clicking are not done here: on a chart they can set or move an order.")
    if name in ("click", "fill"):
        it = next((i for i in items if i["id"] == args.get("id")), None) if "id" in args else None
        if it is None and "x" in args:
            if not items:
                return no("This window gives no list of its controls, so Deskhand cannot tell what a click there would press.")
            it = _at(items, args["x"], args["y"])
        # what the control is called AND what the model says it is pressing: either may give it away
        words = " ".join([(it or {}).get("name", ""), str(args.get("target", ""))])
        if ORDER.search(words):
            return no(f'"{((it or {}).get("name") or args.get("target", ""))[:40]}" is an order or money control.')
        if it is not None and it["kind"] != "text" and nameless(it.get("name")):
            return no("That control has no name (many buy and sell buttons are only an icon), so Deskhand cannot tell what it does.")
        if name == "fill" or (it and it["kind"] == "field"):
            if AMOUNT.search(words) or not SEARCH.search((it or {}).get("name", "")):
                return no("Only a search or symbol field is written in here; any other field may belong to an order.")
        return ""
    focus = next((i for i in items if "focused" in i.get("flags", ())), None)
    calm = (focus is not None and focus["kind"] == "field" and bool(SEARCH.search(focus["name"]))
            and not ORDER.search(focus["name"]) and not AMOUNT.search(focus["name"]))
    if name == "type":
        return "" if calm else no("Text is only typed into a search or symbol field that the list shows as focused.")
    if name == "key":
        keys = [k.strip().lower() for k in str(args.get("keys", "")).split("+")]
        if all(k in MOVING for k in keys) or keys in (["alt", "tab"], ["alt", "shift", "tab"]):
            return ""
        if calm and keys in (["enter"], ["backspace"], ["delete"], ["ctrl", "a"]):
            return ""
        return no("Only arrow, page, Tab and Esc keys are pressed here: other keys can be trading shortcuts, and Enter can confirm an order.")
    return ""
