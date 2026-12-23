"""Things Deskhand refuses whatever the model, the prompt or the permission mode says.

Trading: in a broker's, exchange's or wallet's program or page a model may look, move around and read. It may
never place, change or cancel an order or move money. That is the owner's rule; it is enforced here, on the
action itself, and the owner is not asked (an Allow clicked in passing must not place a trade).

The rule of thumb in a trading window: only what is known to be harmless is done. A control is pressed only if
the window names it and the name is not an order or money word; a click by position only where it lands on such a
control; no sliders, switches or tick boxes; no dragging; keys only for moving about. Anything Deskhand cannot
identify is refused, because a wrong guess here costs money.

What this cannot do: recognise a trading page whose window title does not say so, or judge a command that talks
to a broker directly. The models are told the rule as well, and the owner's Allow covers commands in the asking modes."""
import re

TRADING = re.compile(
    r"tradingview|metatrader|\bmt[45]\b|binance|coinbase|kraken|bybit|\bokx\b|kucoin|bitfinex|bitstamp|bitget|\bmexc\b|"
    r"gate\.io|deribit|hyperliquid|\bdydx\b|uniswap|metamask|phantom wallet|ledger live|trezor|crypto\.com|"
    r"gemini\.com|gemini (exchange|activetrader|trade)|bitpanda|revolut|"
    r"etoro|trading ?212|plus500|interactive brokers|trader workstation|\bibkr\b|thinkorswim|ninjatrader|ctrader|"
    r"robinhood|webull|degiro|freetrade|\boanda\b|forex\.com|saxo|capital\.com|pepperstone|hargreaves lansdown|"
    r"tastytrade|schwab|fidelity|e\*?trade|moomoo|tradestation|\big (trading|markets|index)\b|city index|cmc markets|"
    r"sierra chart|quantower|tradovate|topstep|rithmic|bookmap|dexscreener|jupiter exchange|pancakeswap", re.I)
# Order and money words. "buy" and "sell" count anywhere in a name (BuyMarket, Bought, Sell1); the rest as words.
ORDER = re.compile(
    r"buy|sell|bought|sold|kaufen|verkauf|acheter|vendre|comprar|vender|"
    r"\b(long|short|bid|ask|place|submit|confirm|order|trade|swap|convert|close|cancel|modify|amend|withdraw|deposit|"
    r"transfer|send|pay|approve|sign|execute|flatten|reverse|liquidate|stake|unstake|borrow|repay|redeem|claim|bridge|"
    r"one[- ]click|quick trade|yes|ok|okay|continue|proceed|review|next|done|apply|save|accept|agree|open position|"
    r"exercise|add funds|fund|max|delete|remove|market|limit|stop|transmit|bestätigen|confirmer|confirmar)\b", re.I)
AMOUNT = re.compile(r"\b(qty|quantity|amount|price|size|lots?|volume|units|shares|contracts|leverage|margin|stop|limit|"
                    r"take profit|tp|sl|trigger|slippage|address|recipient|memo)\b|^[\d.,%\s$€£x]+$", re.I)
SEARCH = re.compile(r"search|symbol|ticker|find|filter|look ?up", re.I)
# a second window of a trading program seldom repeats its name: "Order Ticket", "Confirm", "Positions"
TICKET = re.compile(r"\b(order|ticket|trade|confirm\w*|position|buy|sell|deposit|withdraw\w*|transfer|payment)\b", re.I)
SYNTHETIC = re.compile(r"sendkeys|sendinput|sendwait|mouse_event|keybd_event|setcursorpos|pyautogui|pynput|autohotkey|\bahk\b|"
                       r"nircmd|wscript\.shell|xdotool|ydotool|\bxte\b|uiautomation|invokepattern|atspi|dogtail|osascript", re.I)
MOVING = {"up", "down", "left", "right", "page_up", "page_down", "home", "end", "esc", "escape"}
PRESSED = {"tab", "link", "item", "menu", "menu item", "button", "column", "dropdown"}      # kinds that may be clicked at all
WHY = ("Refused: this is a trading program or page ({title}), where the owner allows looking and reading only. "
       "{what} Never place, change or cancel an order or move money, and do not look for another way to do it. "
       "If the task needs it, use done and say that the owner does this part themselves.")


def trading(title, extra=(), seen=False) -> bool:
    """`seen`: a trading window has been open during this job, so a window called "Order Ticket" is one too."""
    title = title or ""
    return (bool(TRADING.search(title)) or any(w.strip() and w.strip().lower() in title.lower() for w in extra)
            or (seen and bool(TICKET.search(title))))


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


def refuse(name, args, view, title=None, extra=(), seen=False) -> str:
    """"" when the action may be done. `view`: the controls of the window in front as last listed (or None);
    `title`: the window that has the keyboard, when that is known better than from the list; `seen`: a trading
    window has been open during this job."""
    view = view or {}
    front = title if title is not None else view.get("title", "")
    here = trading(front, extra, seen)
    near = next((t for t in view.get("others", ()) if trading(t, extra)), "")      # one is open behind the front window
    items = view.get("items", [])

    def no(what, about=None):
        return WHY.format(title=(about or front or near)[:60], what=what)
    if name == "run_command" and (here or near or seen) and SYNTHETIC.search(str(args.get("command", ""))):
        return no("A command that presses keys or buttons is not run while a trading window is open.")
    if not here:
        if near and name in ("click", "double_click", "right_click", "drag", "move") and "id" not in args and "x" in args:
            return no("A trading window is open behind this one, and a click by position could land on it. "
                      "Use the listed controls of the window in front.", near)
        return ""
    if name in ("drag", "right_click", "double_click"):
        return no("Dragging, right-clicking and double-clicking are not done here: on a chart they can set or move an order.")
    if name == "scroll":
        it = _at(items, args.get("x", -1), args.get("y", -1))
        if it is not None and it["kind"] in ("field", "slider", "dropdown"):
            return no("Scrolling over a number box or slider changes its value.")
        return ""
    if name in ("click", "fill"):
        it = next((i for i in items if i["id"] == args.get("id")), None) if "id" in args else None
        if it is None and "x" in args:
            it = _at(items, args["x"], args["y"]) if items else None
            if it is None or it["kind"] == "text":
                return no("A click by position is only done here where it lands on a control the window names, so that "
                          "Deskhand knows what it presses. Use the listed controls, scroll, or the arrow keys.")
        if it is None:
            return no("That control is not in the list.")
        # what the control is called AND what the model says it is pressing: either may give it away
        words = " ".join([it.get("name", ""), str(args.get("target", ""))])
        if nameless(it.get("name")):
            return no("That control has no name (many buy and sell buttons are only an icon), so Deskhand cannot tell what it does.")
        if name == "fill" or it["kind"] == "field":
            if AMOUNT.search(words) or ORDER.search(words) or not SEARCH.search(it.get("name", "")):
                return no("Only a search or symbol field is written in here; any other field may belong to an order.")
            return ""
        if ORDER.search(words) or AMOUNT.search(it.get("name", "")):
            return no(f'"{(it.get("name") or args.get("target", ""))[:40]}" is, or may be, an order or money control.')
        if it["kind"] not in PRESSED:
            return no(f"A {it['kind']} is not worked here: switches, sliders and tick boxes change settings of the account.")
        return ""
    focus = next((i for i in items if "focused" in i.get("flags", ())), None)
    calm = (focus is not None and focus["kind"] == "field" and bool(SEARCH.search(focus["name"]))
            and not ORDER.search(focus["name"]) and not AMOUNT.search(focus["name"]))
    if name == "type":
        text = str(args.get("text", ""))
        if "\t" in text or "\n" in text or "\r" in text:
            return no("Text with Tab or Enter in it is not typed here: those keys move to a button and press it.")
        return "" if calm else no("Text is only typed into a search or symbol field that the list shows as focused.")
    if name == "key":
        keys = [k.strip().lower() for k in str(args.get("keys", "")).split("+")]
        if keys in (["alt", "tab"], ["alt", "shift", "tab"]):
            return ""
        if all(k in MOVING for k in keys):
            if focus is not None and focus["kind"] in ("field", "slider", "dropdown") and not calm:
                return no("Arrow keys change the value of the number box or slider that has the keyboard.")
            return ""
        if calm and keys in (["enter"], ["backspace"], ["delete"], ["ctrl", "a"]):
            return ""
        return no("Only arrow, page and Esc keys are pressed here: other keys can be trading shortcuts, and Tab with Enter "
                  "reaches and presses a button.")
    return ""
