"""Pinterest-Pins aus den echten Shop-Daten (läuft am Ende von build.py).

Schreibt dist/pins/<slug>.jpg (1000x1500) und dist/pins/pins.json (Titel, Text, Link, Board, Alt-Text).
Vorschau aller Pins: /pruefen/pins/ (nur intern, noindex).

Zwei Zielgruppen, ein Versprechen: „Süßigkeiten aus aller Welt entdecken – und sehen, wo's am günstigsten ist.“
Formate (jeweils ein klarer Hebel):
  entdecken  Neugier/Neuheit: „Hast du DAS schon probiert?“ – 4 Sorten einer Welt
  vergleich  Verlustangst: „Gleiche Packung. 4 Shops.“ – Preisspanne mit Datum
  guenstig   geringes Risiko: „Japan-Snacks unter 3 €“ – 6 Sorten
  anlass     konkreter Anlass: Filmabend, Mitbringsel, Adventskalender, Halloween …
  quiz       Selbsttest: „Welcher Snack-Typ bist du?“
Abgeschaltet (AUS): vergleich, guenstig – Preise auf dem Bild veralten, Pins leben monatelang.
Regeln: „Anzeige“ auf jedem Pin, keine Kaufaufforderung, keine Ansprache von Kindern, keine Preise auf Pins,
nur Produkte aus Partner-Feeds (Bilder mit Feed-Erlaubnis), nichts Erfundenes.
"""
import datetime
import io
import json
import random
import re
import urllib.request
from email.utils import format_datetime
from xml.sax.saxutils import escape as xesc, quoteattr
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "generator" / "fonts"
W, H = 1000, 1500
BG, FG, VIO, PINK, ORA, MINT, WHITE = "#EAF6F1", "#2B2350", "#6248E8", "#FF8FB1", "#FFB547", "#9EE3C6", "#FFFFFF"
DOMAIN = "naschpass.oneflowsolution.de"
AUS = {"vergleich", "guenstig"}  # abgeschaltete Formate (Preise auf dem Bild)

# Themenwelt -> (Board, Überschrift-Wort, Suchbegriffe für Titel/Beschreibung)
WELTEN = {
    "japan": ("Japanische & asiatische Süßigkeiten", "aus Japan & Asien", "japanische Süßigkeiten, asiatische Snacks, Mochi, Pocky, Ramune"),
    "usa": ("Amerikanische Süßigkeiten", "aus den USA", "amerikanische Süßigkeiten, US Snacks, Reese's, Takis, Candy"),
    "mexiko": ("Mexikanische Süßigkeiten", "aus Mexiko", "mexikanische Süßigkeiten, scharfe Snacks, Chili Candy"),
    "skandinavien": ("Lakritz & Süßes aus Skandinavien", "aus Skandinavien", "Lakritz, Salmiak, skandinavische Süßigkeiten"),
    "italien": ("Italienische Süßigkeiten", "aus Italien", "italienische Süßigkeiten, Panettone, Cantucci, Torrone"),
    "schweiz": ("Schweizer Schokolade", "aus der Schweiz", "Schweizer Schokolade, Pralinen, Lindt, Toblerone"),
    "sauer-scharf": ("Saure & scharfe Snacks", "sauer & scharf", "saure Süßigkeiten, scharfe Chips, Sour Candy"),
}
ANLASS = {
    "filmabend": ("Snacks für den Filmabend", "FILMABEND?", "Snacks, die auf den Tisch gehören", "Filmabend Snacks, Knabberzeug, Chips, Popcorn"),
    "mitbringsel": ("Süße Mitbringsel & Danke-Geschenke", "KLEINES DANKE?", "Süße Mitbringsel, die gut ankommen", "Mitbringsel, kleine Geschenke, Pralinen, Danke"),
    "adventskalender": ("Adventskalender aus aller Welt", "ADVENTSKALENDER", "24 Türchen, aber mal anders", "Adventskalender Süßigkeiten, Adventskalender für Erwachsene"),
    "halloween": ("Halloween-Süßigkeiten", "HALLOWEEN", "Süßes für die Gruselparty", "Halloween Süßigkeiten, Halloween Party Snacks"),
    "geburtstag": ("Süße Geburtstagsideen", "GEBURTSTAG?", "Süße Ideen zum Verschenken", "Geburtstagsgeschenk Süßigkeiten, Naschbox"),
    "valentinstag": ("Valentinstag: süße Geschenkideen", "VALENTINSTAG?", "Süßes für Verliebte & Freunde", "Valentinstag Geschenk, Süßigkeiten Valentinstag, Pralinen, Schokoherz"),
    "ostern": ("Ostern: Süßes fürs Osternest", "OSTERNEST?", "Schoko-Hasen & Süßes aus aller Welt", "Osternest füllen, Ostergeschenk, Ostersüßigkeiten, Schokohase"),
    "weihnachten": ("Süße Weihnachtsgeschenke", "WEIHNACHTEN", "Süße Geschenkideen aus aller Welt", "Weihnachtsgeschenk Süßigkeiten, Wichtelgeschenk, Nikolaus, Geschenkideen"),
}
SPAR_BOARD = "Snacks günstiger finden – Preisvergleich"
ANLASS_TITEL = {"adventskalender": "Adventskalender mit Süßigkeiten aus aller Welt – Ideen für Erwachsene & Familie",
                "weihnachten": "Süße Weihnachtsgeschenke aus aller Welt – Ideen zum Wichteln & Verschenken",
                "filmabend": "Snacks für den Filmabend: Chips, Popcorn & Süßes aus aller Welt",
                "mitbringsel": "Süße Mitbringsel & kleine Danke-Geschenke",
                "geburtstag": "Süße Geburtstagsideen: Naschgeschenke aus aller Welt",
                "halloween": "Halloween-Süßigkeiten für die Gruselparty",
                "valentinstag": "Valentinstag Süßigkeiten: süße Geschenkideen aus aller Welt",
                "ostern": "Ostersüßigkeiten: Ideen fürs Osternest aus aller Welt"}
QUIZ_NAME = {"schokolade": re.compile(r"schoko|chocolate|choco|kitkat|reese|hershey|m&m", re.I),
             "gummi": re.compile(r"gummi|gummy|sour|jelly|fruchtgummi|candy|warheads|nerds", re.I),
             "chips": re.compile(r"chips|crisps|takis|cheetos|doritos|pringles|tortilla", re.I),
             "getraenke": re.compile(r"cola|soda|ramune|limo|drink|pepper|fanta|sprite|tea|tee", re.I)}
# Suchbegriffe vorn im Titel (so suchen Leute auf Pinterest) und 5–8 Hashtags je Pin
SEO_TITEL = {"japan": "Japanische Süßigkeiten", "usa": "Amerikanische Süßigkeiten", "mexiko": "Mexikanische Süßigkeiten",
             "skandinavien": "Skandinavische Süßigkeiten & Lakritz", "italien": "Italienische Süßigkeiten", "schweiz": "Schweizer Schokolade & Süßes",
             "sauer-scharf": "Saure & scharfe Süßigkeiten"}
TAGS = {
    "japan": "#japanischesüßigkeiten #asiansnacks #pocky #mochi #japanfood",
    "usa": "#amerikanischesüßigkeiten #americancandy #ussnacks #candy #süßigkeiten",
    "mexiko": "#mexikanischesüßigkeiten #mexicancandy #scharf #takis #tamarind",
    "skandinavien": "#lakritz #salmiak #skandinavien #schwedischesüßigkeiten #lakrids",
    "italien": "#italienischesüßigkeiten #cantuccini #amaretti #italienfood",
    "schweiz": "#schweizerschokolade #schokolade #swisschocolate #toblerone",
    "sauer-scharf": "#saurebonbons #sourcandy #scharfesnacks #challenge",
    "vergleich": "#preisvergleich #sparen #sparfuchs #süßigkeiten #snacks",
    "guenstig": "#günstig #snacks #süßigkeiten #ausprobieren",
    "filmabend": "#filmabend #snacks #knabberzeug #movienight #chips",
    "mitbringsel": "#mitbringsel #geschenkidee #danke #pralinen #schokolade",
    "adventskalender": "#adventskalender #adventskalenderideen #weihnachten #advent #süßigkeiten",
    "halloween": "#halloween #halloweenparty #halloweensüßigkeiten #süßesodersaures #gruselparty",
    "geburtstag": "#geburtstag #geburtstagsgeschenk #geschenkidee #naschbox",
    "valentinstag": "#valentinstag #valentinstagsgeschenk #geschenkidee #pralinen #naschpass",
    "ostern": "#ostern #osternest #ostergeschenk #schokohase #naschpass",
    "weihnachten": "#weihnachtsgeschenk #wichtelgeschenk #geschenkidee #weihnachten #süßigkeiten",
    "boxen": "#snackbox #süßigkeitenbox #geschenkbox #geschenkidee #naschen",
    "guenstig-seite": "#sparen #günstignaschen #sparfuchs #süßigkeiten #spartipps",
    "quiz": "#quiz #snacks #süßigkeiten #naschen",
}
try:
    BRANDS = {k.lower(): v.get("welt") for k, v in json.loads((HERE / "brands.json").read_text(encoding="utf-8"))["brands"].items()}
except Exception:
    BRANDS = {}
# Welche Herkunft eine Entdecken-Welt wirklich zeigen soll (sonst landen z. B. Nacho-Chips aus Österreich bei „Mexiko“)
# Typische Marken/Sorten je Welt: Entdecken-Pins sollen „Was ist DAS?“ auslösen, nicht „Kenn ich vom Supermarkt“
TYPISCH = {
    "japan": r"pocky|pepero|hi-?chew|ramune|mochi|koikeya|karamucho|calbee|meiji|glico|buldak|samyang|yan ?yan|kinoko|tao kae noi|choco ?pie",
    "usa": r"reese|hershey|twinkie|jolly rancher|warheads|airheads|nerds|takis|cheetos|lucky charms|pop-?tarts|sour patch|swedish fish|jelly belly|root beer|dr\.? ?pepper|mountain dew|fluff|goldfish|cheez-?it|trolli crawlers|kool-?aid",
    "mexiko": r"takis|pulparindo|lucas|vero|de la rosa|mazap[aá]n|pel[oó]n|duvalin|rockaleta|taj[ií]n|valentina|barcel|tamarind|chamoy|jarritos",
    "skandinavien": r"lakrids|salmiak|fazer|malaco|cloetta|ahlgren|djungelvr|l[äa]kerol|toms|nordthy|marabou|kanelbull|turkisk|pantteri|haribo salt",
    "italien": r"baci|perugina|loacker|panettone|pandoro|cantucci|amaretti|torrone|baiocchi|pan di stelle|ringo|kinder bueno|galbusera|novi|venchi|fabbri",
    "schweiz": r"lindt|toblerone|spr[üu]ngli|ragusa|k[äa]gi|cailler|frey|ovomaltine|ricola|halba|camille bloch|villars",
    "sauer-scharf": r"warheads|takis|toxic waste|sour patch|buldak|hot chip|cry ?baby|mega sour|reaper|carolina|sour|chili|scharf|extreme",
}
ECHT = {"japan": {"japan", "korea", "asien"}, "usa": {"usa"}, "mexiko": {"mexiko"}, "skandinavien": {"skandinavien"},
        "italien": {"italien"}, "schweiz": {"schweiz"}}


# ---------------------------------------------------------------------------------------------------------------
# Täglicher Pin-Feed für Pinterest (RSS): ein neuer Pin pro Tag, zwei Feeds (laender, anlaesse)
# ---------------------------------------------------------------------------------------------------------------
FEED_TAGE = 14  # so viele Tage (heute eingeschlossen) stehen im Feed
FEEDS = {"laender": ("Naschpass: Süßigkeiten aus aller Welt", "Täglich ein neuer Pin: Süßigkeiten und Snacks aus Japan, den USA, Mexiko, Skandinavien, Italien und der Schweiz."),
         "anlaesse": ("Naschpass: Süße Ideen für jeden Anlass", "Täglich ein neuer Pin: Snacks und süße Geschenkideen für Filmabend, Geburtstag, Advent, Ostern und mehr.")}
# Immergrüne Ziele im Wechsel (Länder und Anlässe abwechselnd), saisonale Ziele haben in ihrem Fenster Vorrang
IMMERGRUEN = ["japan", "filmabend", "usa", "mitbringsel", "mexiko", "geburtstag", "skandinavien", "guenstig", "italien", "quiz", "schweiz", "sauer-scharf"]
SAISON_ZIELE = ["valentinstag", "ostern", "adventskalender", "halloween", "weihnachten", "wichteln"]
SAISON_SLOTS = (0, 2, 4)  # 3 von 7 Tagen gehen an die Saison-Ziele


def ostersonntag(jahr):
    """Gaußsche Osterformel (gleich wie in build.py, hier nachgebaut, weil build.py beim Import baut)."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return datetime.date(jahr, (h + l - 7 * m + 114) // 31, ((h + l - 7 * m + 114) % 31) + 1)


def saison_fenster(jahr):
    """Fenster der Saison-Ziele, die in `jahr` ihren Höhepunkt haben: {ziel: (von, bis)}."""
    D = datetime.date
    td = datetime.timedelta
    o = ostersonntag(jahr)
    return {"valentinstag": (D(jahr, 2, 14) - td(days=60), D(jahr, 2, 14)),
            "ostern": (o - td(days=60), o + td(days=1)),
            "adventskalender": (D(jahr, 8, 15), D(jahr, 11, 30)),
            "halloween": (D(jahr, 9, 1), D(jahr, 10, 31)),
            "weihnachten": (D(jahr, 10, 1), D(jahr, 12, 24)),
            "wichteln": (D(jahr, 11, 1), D(jahr, 12, 6))}


def saison_aktiv(datum):
    """Saison-Ziele, deren Fenster `datum` einschließt (Valentinstag-Fenster beginnt im Dezember des Vorjahres)."""
    aktiv = set()
    for jahr in (datum.year, datum.year + 1):
        for z, (von, bis) in saison_fenster(jahr).items():
            if von <= datum <= bis:
                aktiv.add(z)
    return [z for z in SAISON_ZIELE if z in aktiv]


def plan_tag(datum, verfuegbar):
    """Genau ein Pin pro Tag: (feed, ziel), nur aus `verfuegbar`; (None, None) wenn nichts baubar ist. Deterministisch je Datum."""
    n = datum.toordinal()
    saison = [z for z in saison_aktiv(datum) if z in verfuegbar]
    ziel = None
    if saison and n % 7 in SAISON_SLOTS:
        ziel = saison[((n // 7) * len(SAISON_SLOTS) + SAISON_SLOTS.index(n % 7)) % len(saison)]
    else:
        for k in range(len(IMMERGRUEN)):
            z = IMMERGRUEN[(n + k) % len(IMMERGRUEN)]
            if z in verfuegbar:
                ziel = z
                break
    if not ziel:
        return None, None
    return ("laender" if ziel in WELTEN else "anlaesse"), ziel


# Zweite Überschrift je Anlass (die erste steht in ANLASS); die dritte ist „<n> Ideen: <Überschrift>“
ANLASS_KOPF2 = {"filmabend": "Snacks für\nden Filmabend", "mitbringsel": "Süßes als\nMitbringsel", "adventskalender": "24 Türchen,\nmal anders",
                "halloween": "Gruselige\nSnacks", "geburtstag": "Süße Ideen\nzum Geburtstag", "valentinstag": "Süßes für\nVerliebte",
                "ostern": "Fürs\nOsternest", "weihnachten": "Süße\nGeschenkideen", "wichteln": "Süßes\nzum Wichteln", "guenstig": "Naschen &\nSparen"}
QUIZ_KOEPFE = ["Welcher\nSnack-Typ bist du?", "Dein Snack-Typ:\nSüß, sauer, salzig?", "Snack-Quiz:\nWas passt zu dir?"]


def kuerzen(t, n=100):
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0].rstrip(" ,:–-") + "…"


def beschreibung(pl):
    tags = TAGS.get(pl.get("cid") or pl["slug"].split("-", 1)[-1]) or TAGS.get(pl["kind"], "")
    return (pl["desc"][:430].rstrip() + " " + tags + " #naschpass").strip()[:500]


def variante(pl, dat, ziel, waehle, quiz_wahl):
    """Tages-Variante eines Ziels: gleiche Kandidaten wie der normale Pin, aber nach Datum gemischt (random.Random(f"{datum}-{ziel}"))."""
    rng = random.Random(f"{dat.isoformat()}-{ziel}")
    if pl["kind"] == "quiz":
        items = quiz_wahl(rng)
    else:
        items = waehle(pl["pool"], pl["need"], rng, pl.get("sortkey"))
    if len(items) < pl.get("min", 4):
        raise ValueError("zu wenig Produkte")
    n = pl["n"]
    if pl["kind"] == "entdecken":
        kopf = rng.choice([None, f"Süßes\n{pl['wo']}", f"{n} Sorten\n{pl['wo']}"])
        t = [pl["title_fn"](items), f"{pl['seo']}: {n} Sorten entdecken", f"{pl['seo']} online: {', '.join(marken3(items))} & mehr"]
    elif pl["kind"] == "quiz":
        kopf = rng.choice(QUIZ_KOEPFE)
        t = [pl["title"], "Snack-Typ Quiz: Welche Süßigkeiten passen zu dir?", "Snack-Quiz: 5 Fragen und dein Naschpass-Typ"]
    else:
        kopf = rng.choice([None, ANLASS_KOPF2.get(ziel), f"{n} {pl['einheit']}:\n{pl['head']}"])
        t = [pl["title"], f"{pl['seo']}: {n} {pl['einheit']} aus aller Welt", f"{pl['seo']}: {', '.join(marken3(items))} & mehr"]
    return dict(pl, items=items, kopf=kopf, title=kuerzen(rng.choice(t)), datum=dat, ziel=ziel)


def mesz(d):
    """Hat Europa/Berlin am Datum Sommerzeit? (letzter Sonntag im März bis letzter Sonntag im Oktober; 06:00 liegt nie im Umschaltfenster)"""
    def letzter_so(m):
        x = datetime.date(d.year, m, 31)
        return x - datetime.timedelta(days=(x.weekday() + 1) % 7)
    return letzter_so(3) <= d < letzter_so(10)


def pubdate(d):
    tz = datetime.timezone(datetime.timedelta(hours=2 if mesz(d) else 1))
    return format_datetime(datetime.datetime(d.year, d.month, d.day, 6, 0, tzinfo=tz))


def schreibe_feeds(out, eintraege):
    """RSS 2.0 je Feed nach out/rss/<feed>.xml. eintraege: Dicts mit feed, datum, ziel, datei, bytes, title, desc, link."""
    (out / "rss").mkdir(exist_ok=True)
    pfade = {}
    for feed, (titel, besch) in FEEDS.items():
        items = sorted((x for x in eintraege if x["feed"] == feed), key=lambda x: x["datum"], reverse=True)
        xml = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom"><channel>',
               f"<title>{xesc(titel)}</title><link>https://{DOMAIN}/</link><description>{xesc(besch)}</description><language>de-de</language>",
               f'<atom:link href="https://{DOMAIN}/pins/rss/{feed}.xml" rel="self" type="application/rss+xml"/>']
        for x in items:
            url = f"https://{DOMAIN}/pins/v/{x['datei']}"
            xml.append("<item>"
                       f"<title>{xesc(x['title'])}</title><description>{xesc(x['desc'])}</description><link>{xesc(x['link'])}</link>"
                       f'<guid isPermaLink="false">naschpass-{x["datum"].isoformat()}-{xesc(x["ziel"])}</guid><pubDate>{pubdate(x["datum"])}</pubDate>'
                       f'<enclosure url={quoteattr(url)} type="image/jpeg" length="{x["bytes"]}"/>'
                       f'<media:content url={quoteattr(url)} medium="image" type="image/jpeg" width="{W}" height="{H}"/></item>')
        xml.append("</channel></rss>")
        (out / "rss" / f"{feed}.xml").write_text("\n".join(xml) + "\n", encoding="utf-8")
        pfade[feed] = f"/pins/rss/{feed}.xml"
    return pfade


FEED_INFO = {}  # vom letzten make(): Plan der nächsten 30 Tage, Varianten, Feed-Pfade (für die Prüfseite in build.py)


def font(name, size, weight=None):
    f = ImageFont.truetype(str(FONTS / name), size)
    if weight:
        try:
            f.set_variation_by_axes([min(max(size, 14), 32), weight])
        except Exception:
            pass
    return f


def anton(s):
    return font("Anton-Regular.ttf", s)


def inter(s, w=500):
    return font("Inter.ttf", s, w)


def wrap(d, text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit(d, text, maxw, maxlines, start, mn, fn=anton):
    s = start
    while s > mn:
        f = fn(s)
        ls = wrap(d, text, f, maxw)
        if len(ls) <= maxlines and all(d.textlength(x, font=f) <= maxw for x in ls):
            return f, ls
        s -= 4
    f = fn(mn)
    return f, wrap(d, text, f, maxw)[:maxlines]


def rrect(img, box, r, fill, outline=None, width=0):
    ImageDraw.Draw(img).rounded_rectangle(box, r, fill=fill, outline=outline, width=width)


def shadow(img, box, r=36, off=10, blur=18, alpha=60):
    x0, y0, x1, y1 = box
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + off, x1, y1 + off), r, fill=(43, 35, 80, alpha))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))


def paste_fit(img, pic, box, pad=18):
    x0, y0, x1, y1 = box
    p = pic.copy()
    p.thumbnail((x1 - x0 - 2 * pad, y1 - y0 - 2 * pad), Image.LANCZOS)
    img.alpha_composite(p, (x0 + (x1 - x0 - p.width) // 2, y0 + (y1 - y0 - p.height) // 2))


def card(img, box, pic, label=None, tag=None):
    shadow(img, box)
    rrect(img, box, 36, WHITE)
    x0, y0, x1, y1 = box
    lab_h = 0
    d = ImageDraw.Draw(img)
    if label:
        f, ls = fit(d, label, x1 - x0 - 40, 2, 30, 22, lambda s: inter(s, 650))
        lab_h = len(ls) * int(f.size * 1.2) + 26
        y = y1 - lab_h + 10
        for ln in ls:
            d.text(((x0 + x1) // 2, y), ln, font=f, fill=FG, anchor="ma")
            y += int(f.size * 1.2)
    if pic:
        paste_fit(img, pic, (x0, y0, x1, y1 - lab_h))
    if tag:
        f = inter(26, 750)
        tw = d.textlength(tag, font=f) + 34
        rrect(img, (x0 + 16, y0 + 16, x0 + 16 + tw, y0 + 62), 23, VIO)
        d.text((x0 + 16 + tw / 2, y0 + 39), tag, font=f, fill=WHITE, anchor="mm")


def base(kicker, bgcol=BG, pill=FG):
    img = Image.new("RGBA", (W, H), bgcol)
    d = ImageDraw.Draw(img)
    # Konfetti-Akzente (fest verteilt, nicht zufällig -> gleiche Pins bei jedem Build)
    for (x, y, c, r) in [(70, 125, PINK, 14), (930, 110, ORA, 16), (960, 210, MINT, 10), (36, 200, VIO, 8)]:
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    # Kopfzeile: Anzeige + Marke
    f = inter(24, 700)
    rrect(img, (40, 40, 40 + d.textlength("Anzeige", font=f) + 30, 80), 20, "#FFFFFFCC")
    d.text((55, 60), "Anzeige", font=f, fill=FG, anchor="lm")
    f = anton(34)
    d.text((W - 48, 60), "NASCHPASS", font=f, fill=FG, anchor="rm")
    if kicker:
        f = inter(30, 700)
        tw = d.textlength(kicker, font=f) + 44
        rrect(img, ((W - tw) / 2, 120, (W + tw) / 2, 172), 26, pill)
        d.text((W / 2, 146), kicker, font=f, fill=WHITE, anchor="mm")
    return img, d


def headline(img, d, text, y, size=118, color=FG, maxlines=3):
    """Überschrift in Anton, groß; '\n' erzwingt Zeilenumbrüche (z. B. „Gleiche Packung.\n3 Shops.“)."""
    text = text.upper()
    if "\n" in text:
        ls = text.split("\n")
        s = size
        while s > 60 and any(d.textlength(x, font=anton(s)) > W - 120 for x in ls):
            s -= 4
        f = anton(s)
    else:
        f, ls = fit(d, text, W - 120, maxlines, size, 64)
    for ln in ls:
        d.text((W / 2, y), ln, font=f, fill=color, anchor="ma")
        y += int(f.size * 1.05)
    return y


def footer(img, d, cta, sub=None):
    f = inter(36, 750)
    tw = d.textlength(cta, font=f) + 70
    shadow(img, ((W - tw) / 2, 1330, (W + tw) / 2, 1408), r=39, off=6, blur=10, alpha=50)
    rrect(img, ((W - tw) / 2, 1330, (W + tw) / 2, 1408), 39, VIO)
    d.text((W / 2, 1369), cta, font=f, fill=WHITE, anchor="mm")
    d.text((W / 2, 1450), sub or DOMAIN, font=inter(26, 600), fill=FG, anchor="mm")


def clean_name(n, maxlen=34):
    n = re.split(r"\s+[-–|]\s+", n)[0]
    n = re.sub(r",?\s*\d+(?:[.,]\d+)?\s*(g|kg|ml|l|gramm|stück|stk)\b.*$", "", n, flags=re.I).strip(" ,")
    return n if len(n) <= maxlen else n[:maxlen - 1].rsplit(" ", 1)[0] + "…"


def marken3(sel):
    """Bis zu 3 Markennamen für Pin-Titel (statt abgeschnittener Produktnamen mit „…“)."""
    out = []
    for p in sel:
        b = (p.get("brand") or p["name"].split()[0]).strip()
        if len(b) < 3:  # „Q“ (Q Mochi) -> „Q Mochi“
            b = " ".join(p["name"].split()[:2])
        if b and b.lower() not in {x.lower() for x in out}:
            out.append(b)
    return out[:3]


def make(dist, products, cats, cat_items, facets, euro, today, top_brands, log=print):
    out = dist / "pins"
    out.mkdir(parents=True, exist_ok=True)
    cache = HERE / "img_cache"
    by_cat = {c["id"]: c for c in cats}
    datum = today.strftime("%d.%m.%Y")

    def local(p):
        im = p.get("image", "")
        if im.startswith("/i/") and (cache / im[3:]).exists():
            return cache / im[3:]
        return None

    # Pins zeigen nur klassisches Naschzeug: kein Öl/Tee/Feinkost, nichts, was nach Kostüm/Erotik klingt.
    # Lizenzfiguren (Peppa, Minions …) sind ok: Zielgruppe sind Eltern, Texte sprechen nie Kinder direkt an.
    BAD = re.compile(r"sexy|erotik|dessous|dirndl|kost[üu]m|\b[öo]l\b|kernöl|kernoel|essig|tee\b|kaffee|gewürz", re.I)
    KERN = {"schokolade", "pralinen", "gummi", "bonbons", "chips", "snacks", "kekse", "getraenke", "boxen", "eis"}
    usable = lambda p: (p.get("source") == "awin" and local(p) and (p.get("imgkb") or 99) >= 7
                        and not BAD.search(p["name"])
                        and bool(KERN & facets(p).get("art", set())))

    # Große Bilder nur für die Produkte holen, die wirklich auf Pins landen
    picked = {}

    def want(p):
        picked[id(p)] = p
        return p

    plans = []
    kand = {}  # alle Ziele mit Kandidaten-Pool (unabhängig von der Saison), Grundlage für Tages-Varianten und Feeds

    def waehle(pool, n, rng=None, sortkey=None):
        """Bis zu n Produkte aus dem Pool, je Marke eins. Mit rng: gemischt (Tages-Variante), sonst Pool-Reihenfolge."""
        pool = list(pool)
        if rng:
            rng.shuffle(pool)
        if sortkey:
            pool.sort(key=sortkey)
        seen, sel = set(), []
        for p in pool:  # Abwechslung: nicht 4x dieselbe Marke
            b = (p.get("brand") or p["name"].split()[0]).lower()
            if b in seen:
                continue
            seen.add(b)
            sel.append(p)
            if len(sel) == n:
                break
        return sel

    # 1) Entdecken je Welt
    for cid, (board, wo, kw) in WELTEN.items():
        if cid not in by_cat:
            continue
        items = [p for p in cat_items(by_cat[cid]) if usable(p)]
        echt = ECHT.get(cid)

        def neu(p):  # „Hast du das schon probiert?“: echte Herkunft, keine Supermarkt-Riesen, Marke nicht aus DE/AT
            b = (p.get("brand") or "").lower()
            if echt and p.get("land") not in echt:
                return False
            if BRANDS.get(b) in ("deutschland", "oesterreich"):
                return False
            return not (b in top_brands and cid not in ("japan",))
        rx = re.compile(TYPISCH.get(cid, r"$^"), re.I)
        marke_ok = lambda p: not echt or BRANDS.get((p.get("brand") or "").lower()) in (None, *echt)  # kein schottischer Matcha auf dem Japan-Pin
        pool = [p for p in items if rx.search(p["name"] + " " + (p.get("brand") or "")) and marke_ok(p)]
        if len(pool) < 4:
            pool = [p for p in items if neu(p)]
        if len(pool) < 4:
            pool = items
        n = len(items)
        kand[cid] = dict(kind="entdecken", slug=f"entdecken-{cid}", board=board, pool=pool, need=4, min=4, cid=cid, wo=wo, n=n, kw=kw,
                         link=f"/kategorie/{cid}/", feed="laender",
                         title_fn=lambda sel, cid=cid, wo=wo: f"{SEO_TITEL.get(cid, 'Süßigkeiten ' + wo)} online kaufen: {', '.join(marken3(sel))} & mehr",
                         seo=SEO_TITEL.get(cid, "Süßigkeiten " + wo), einheit="Sorten",
                         desc=f"Hast du die schon probiert? {n} Sorten {wo} an einem Ort entdecken, mit Preisen und Links zu den Shops. {kw}. Anzeige: Links zu Partner-Shops.")
        sel = waehle(pool, 4)
        if len(sel) == 4:
            pl = dict(kand[cid], items=[want(p) for p in sel])
            pl["title"] = pl["title_fn"](sel)
            plans.append(pl)
    # 2) Preisvergleich: bekannte Marken, gleiche Packung, deutlicher Unterschied
    cands = []
    for p in products:
        if not (p.get("offers") and p.get("offers_same") and usable(p) and p.get("price")):
            continue
        brand = (p.get("brand") or "").lower()
        if brand not in top_brands and not any(p["name"].lower().startswith(b) for b in top_brands):
            continue
        hi = max([o["p"] for o in p["offers"]] + [p["price"]])
        lo = min([o["p"] for o in p["offers"]] + [p["price"]])
        spread = hi - lo
        if spread >= 0.4 and hi / lo >= 1.15:
            cands.append((len(p["offers"]), spread / hi, p, hi))
    cands.sort(key=lambda x: (-x[0], -x[1]))
    cands = [(r, p, hi) for _, r, p, hi in cands]
    seen = set()
    for rel, p, hi in cands:
        st = clean_name(p["name"], 60).lower()
        if st in seen:
            continue
        seen.add(st)
        want(p)
        name = clean_name(p["name"], 40)
        n = len(p["offers"]) + 1
        plans.append(dict(kind="vergleich", slug="vergleich-" + re.sub(r"[^a-z0-9]+", "-", st).strip("-")[:40], board=SPAR_BOARD, items=[p],
                          link="/shop/?q=" + urllib.request.quote(clean_name(p["name"], 60)),
                          title=f"{name} günstig kaufen? {n} Shops im Preisvergleich",
                          desc=f"Gleiche Packung {name}, {n} Online-Shops im Vergleich (Preise Stand {datum}, ggf. zzgl. Versand). "
                               f"Naschpass zeigt bei über 12.000 Süßigkeiten, wo du am wenigsten zahlst. Anzeige: Links zu Partner-Shops."))
        if sum(1 for x in plans if x["kind"] == "vergleich") >= 12:
            break
    # 3) Unter 3 € je Welt
    for cid in ("japan", "usa", "skandinavien", "mexiko"):
        if cid not in by_cat:
            continue
        board, wo, kw = WELTEN[cid]
        items = [p for p in cat_items(by_cat[cid]) if usable(p) and p.get("price") and p["price"] < 3]
        seen, sel = set(), []
        for p in items:
            b = (p.get("brand") or p["name"].split()[0]).lower()
            if b not in seen:
                seen.add(b)
                sel.append(want(p))
            if len(sel) == 6:
                break
        if len(sel) == 6:
            plans.append(dict(kind="guenstig", slug=f"unter-3-euro-{cid}", board=board, items=sel, wo=wo, cid=cid,
                              link=f"/kategorie/{cid}/",
                              title=f"{SEO_TITEL.get(cid, 'Snacks ' + wo)} unter 3 € – günstig Neues probieren",
                              desc=f"6 Sorten {wo} für unter 3 € (Preise Stand {datum}): klein anfangen, Neues probieren. {kw}. Anzeige: Links zu Partner-Shops."))
    # 4) Anlässe (Saison nur in der Saison)
    def anlass_plan(cid, board, head, sub, kw, c):
        items = [p for p in cat_items(c) if usable(p)]
        key = None
        if cid in ("adventskalender", "weihnachten"):  # Naschpass-Kern zuerst: Herkunft außerhalb DE/AT
            key = lambda p: p.get("land") in (None, "deutschland", "oesterreich")
            items.sort(key=key)
        return dict(kind="anlass", slug=f"anlass-{cid}", board=board, pool=items, need=5, min=4, head=head, sub=sub, n=len(items), kw=kw,
                    link=f"/kategorie/{cid}/", feed="anlaesse", sortkey=key, einheit="Ideen", seo=" ".join(w[:1].upper() + w[1:] for w in kw.split(",")[0].split()),
                    title=ANLASS_TITEL.get(cid, f"{board}: {len(items)} Ideen aus aller Welt"),
                    desc=f"{sub}: {len(items)} Ideen aus aller Welt an einem Ort, mit Preisen und Links zu den Shops. {kw}. Anzeige: Links zu Partner-Shops.")

    for cid, (board, head, sub, kw) in ANLASS.items():
        c = by_cat.get(cid)
        if not c:
            continue
        pl = anlass_plan(cid, board, head, sub, kw, c)
        kand[cid] = pl
        se = c.get("season")
        if se:
            md = today.strftime("%m-%d")
            if not (se[0] <= md <= se[1]):
                continue
        sel = waehle(pl["pool"], 5)
        if len(sel) >= 4:
            plans.append(dict(pl, items=[want(p) for p in sel]))
    # 4b) Günstig naschen -> /guenstig/ (Preis-Radar), keine Preise auf dem Bild
    gut = [p for p in products if p.get("gut") and usable(p)]
    gpl = dict(kind="anlass", slug="anlass-guenstig", board="Günstig naschen – Spartipps", pool=gut, need=5, min=4, head="GÜNSTIG NASCHEN",
               sub="Gute Preise je kg aus vielen Shops", n=len(gut), link="/guenstig/", cid="guenstig-seite", feed="anlaesse", einheit="Sorten",
               kw="Süßigkeiten günstig kaufen, sparen beim Naschen", seo="Süßigkeiten günstig kaufen",
               title=f"Süßigkeiten günstig kaufen: {len(gut)} Sorten mit gutem Preis je kg",
               desc=f"Schokolade, Fruchtgummi, Chips und mehr mit gutem Preis je kg, aus mehreren Online-Shops verglichen. "
                    "Süßigkeiten günstig kaufen, sparen beim Naschen, Großpackungen. Anzeige: Links zu Partner-Shops.")
    kand["guenstig"] = gpl
    sel = waehle(gut, 5)
    if len(sel) >= 4:
        plans.append(dict(gpl, items=[want(p) for p in sel]))
    # 4c) Wichteln & Nikolaus -> /wichtelgeschenke/ (Saison 15.11.–20.12.; der Feed hat sein eigenes Fenster)
    pool = [p for c in cats if c["id"] in ("weihnachten", "mitbringsel") for p in cat_items(c)]
    pool = list({id(p): p for p in pool}.values())  # ohne Doppelte
    w = [p for p in pool if p.get("price") and p["price"] <= 10 and p.get("shop") != "REWE" and usable(p)
         and not re.search(r"adventskalender|chips|tortilla|backmischung|streusel|anr(ü|ue)hren|kürbis|halloween|pimp your|drip|zuckerschrift|gewürz", p["name"], re.I)]
    wpl = dict(kind="anlass", slug="anlass-wichteln", board="Süße Weihnachtsgeschenke", pool=w, need=5, min=4, head="WICHTELN?",
               sub="Süße Ideen unter 10 €", n=len(w), link="/wichtelgeschenke/", cid="weihnachten", feed="anlaesse", einheit="Ideen",
               kw="Wichtelgeschenke, Nikolausgeschenke, kleine Geschenke", seo="Wichtelgeschenke",
               title="Wichtelgeschenke & Nikolausgeschenke unter 10 Euro: süße Ideen aus aller Welt",
               desc="Kleine süße Geschenke unter 10 Euro zum Wichteln, für Kollegen oder zu Nikolaus: Marzipan, Lebkuchen, "
                    "Lakritz und Süßes aus aller Welt. Anzeige: Links zu Partner-Shops.")
    kand["wichteln"] = wpl
    if (11, 15) <= (today.month, today.day) <= (12, 20):
        sel = waehle(w, 5)
        if len(sel) >= 4:
            plans.append(dict(wpl, items=[want(p) for p in sel]))
    # 5) Quiz
    def quiz_wahl(rng=None):
        out = []
        for art in ("schokolade", "gummi", "chips", "getraenke"):
            cand = [x for x in products if usable(x) and x not in out and art in facets(x).get("art", set())
                    and QUIZ_NAME[art].search(x["name"])  # Bild muss zum Etikett passen (keine Skittles unter „Schoko“)
                    and x.get("land") in ("japan", "usa", "korea", "asien", "mexiko")]
            if rng:
                rng.shuffle(cand)
            if cand:
                out.append(cand[0])
        return out
    qpl = dict(kind="quiz", slug="quiz-snack-typ", board="Snack-Ideen & Naschtipps", link="/quiz/", feed="anlaesse", n=0, kw="Snack Quiz", einheit="Ideen",
               seo="Snack-Typ Quiz", title="Welcher Snack-Typ bist du? Das Naschpass-Quiz",
               desc="5 Fragen, dein Snack-Typ und passende Süßigkeiten aus aller Welt. Süß, sauer, salzig oder scharf? Anzeige: Links zu Partner-Shops.")
    kand["quiz"] = qpl
    quiz_items = quiz_wahl()
    if len(quiz_items) == 4:
        plans.append(dict(qpl, items=[want(p) for p in quiz_items]))

    # Tages-Varianten für die Feeds: je Tag ein Pin, Auswahl und Überschrift nach Datum gemischt (deterministisch)
    verfuegbar = set()
    for z, pl in kand.items():
        if (z == "quiz" and len(quiz_wahl()) == 4) or (z != "quiz" and len(waehle(pl["pool"], pl["need"])) >= pl["min"]):
            verfuegbar.add(z)
    var_plans = []
    for k in range(FEED_TAGE):
        dat = today - datetime.timedelta(days=k)
        feed, ziel = plan_tag(dat, verfuegbar)
        if not ziel:
            continue
        try:
            vp = variante(kand[ziel], dat, ziel, waehle, quiz_wahl)
            for p in vp["items"]:
                want(p)
            var_plans.append(vp)
        except Exception as ex:
            log(f"[Pins] Variante {dat} {ziel} übersprungen ({type(ex).__name__}: {ex})")

    # Große Bilder parallel laden (Fallback: kleines Bild aus dem Cache)
    def big(p):
        src = p.get("isrc")
        if src and src.startswith("http"):
            try:
                req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0 (naschpass-pins)"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    data = r.read()
                im = Image.open(io.BytesIO(data))
                if im.width >= 300 and im.height >= 300:
                    return id(p), im
            except Exception:
                pass
        return id(p), Image.open(local(p))

    with ThreadPoolExecutor(max_workers=8) as ex:
        pics = dict(ex.map(big, picked.values()))

    def rgba(p):
        im = pics[id(p)]
        if im.mode in ("P", "LA", "RGBA"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, WHITE)
            bg.alpha_composite(im)
            return bg
        return im.convert("RGBA")

    # Pins leben monatelang, Preise veralten in Tagen: keine Formate mit Preisen auf dem Bild (Plan 30.10.2026).
    # Mini-Ersparnisse (z. B. 0,40 € bei Pringles) frisst außerdem der Versand.
    plans = [pl for pl in plans if pl["kind"] not in AUS]

    def zeichne(pl):
        k = pl["kind"]
        BOTTOM = 1305  # darunter: Knopf + Adresse
        if k == "entdecken":
            img, d = base(f"{pl['n']} Sorten {pl['wo']}")
            y = headline(img, d, pl.get("kopf") or "Hast du das\nschon probiert?", 205, 120) + 50
            ch = (BOTTOM - y - 20) // 2
            boxes = [(60, y, 490, y + ch), (510, y, 940, y + ch), (60, y + ch + 20, 490, BOTTOM), (510, y + ch + 20, 940, BOTTOM)]
            for bx, p in zip(boxes, pl["items"]):
                card(img, bx, rgba(p), clean_name(p["name"], 30))
            footer(img, d, "Alle Sorten entdecken")
        elif k == "vergleich":
            p = pl["items"][0]
            rows = sorted([(p.get("shop", ""), p["price"])] + [(o["s"], o["p"]) for o in p["offers"]], key=lambda x: x[1])[:5]
            img, d = base(f"Preisvergleich · Stand {datum}")
            y = headline(img, d, f"Gleiche Packung.\n{len(rows)} Shops.", 205, 116) + 20
            f, ls = fit(d, clean_name(p["name"], 60), W - 160, 2, 46, 30, lambda s: inter(s, 750))
            rh = 84
            tab_h = len(ls) * int(f.size * 1.2) + 24 + rh * len(rows)
            pic_bottom = BOTTOM - tab_h - 10
            card(img, (190, y, 810, pic_bottom), rgba(p))
            ty = pic_bottom + 22
            for ln in ls:
                d.text((W / 2, ty), ln, font=f, fill=FG, anchor="ma")
                ty += int(f.size * 1.2)
            ty += 6
            for i, (sh, pr) in enumerate(rows):
                best = i == 0
                rrect(img, (110, ty, 890, ty + rh - 12), 24, MINT if best else WHITE)
                d.text((140, ty + (rh - 12) / 2), sh + ("  · günstigster" if best else ""), font=inter(32, 750 if best else 550), fill=FG, anchor="lm")
                d.text((860, ty + (rh - 12) / 2), euro(pr), font=inter(34, 800 if best else 600), fill=FG, anchor="rm")
                ty += rh
            footer(img, d, "Preise vergleichen", f"ggf. zzgl. Versand · {DOMAIN}")
        elif k == "guenstig":
            img, d = base(f"Stand {datum}")
            y = headline(img, d, f"Snacks {pl['wo']}", 205, 104, maxlines=2)
            d.text((W / 2, y - 6), "UNTER 3 €", font=anton(156), fill=VIO, anchor="ma")
            y += 185
            bw, gx, gy = 280, 30, 26
            bh = min(420, (BOTTOM - y - gy) // 2)
            for i, p in enumerate(pl["items"]):
                cx, cy = 60 + (i % 3) * (bw + gx), y + (i // 3) * (bh + gy)
                card(img, (cx, cy, cx + bw, cy + bh), rgba(p), clean_name(p["name"], 18), tag=euro(p["price"]))
            footer(img, d, "Neues ausprobieren")
        elif k == "anlass":
            img, d = base(pl["sub"])
            kopf = pl.get("kopf") or pl["head"]
            y = headline(img, d, kopf, 205, 120 if "\n" in kopf else 150, maxlines=2) + 50
            items = pl["items"]
            top_h = int((BOTTOM - y) * 0.6)
            sh_ = (top_h - 20) // 2
            card(img, (60, y, 600, y + top_h), rgba(items[0]))
            card(img, (620, y, 940, y + sh_), rgba(items[1]))
            card(img, (620, y + sh_ + 20, 940, y + top_h), rgba(items[2]))
            for i, p in enumerate(items[3:5]):
                card(img, (60 + i * 450, y + top_h + 20, 490 + i * 450, BOTTOM), rgba(p))
            footer(img, d, f"{pl['n']} Ideen ansehen")
        else:  # quiz
            img, d = base("5 Fragen · 1 Minute", FG, pill=VIO)
            y = headline(img, d, pl.get("kopf") or "Welcher\nSnack-Typ bist du?", 205, 130, color=WHITE) + 25
            ch = (BOTTOM - y - 20) // 2
            labels = ["Schoko", "Fruchtgummi", "Chips", "Limo"]
            for i, (p, lab) in enumerate(zip(pl["items"], labels)):
                cx, cy = 60 + (i % 2) * 450, y + (i // 2) * (ch + 20)
                card(img, (cx, cy, cx + 430, cy + ch), rgba(p), tag=lab)
            footer(img, d, "Quiz starten")
            rrect(img, (0, 1430, W, H), 0, FG)
            d.text((W / 2, 1450), DOMAIN, font=inter(26, 600), fill=WHITE, anchor="mm")
        return img

    manifest = []
    for pl in plans:
        img = zeichne(pl)
        img.convert("RGB").save(out / f"{pl['slug']}.jpg", "JPEG", quality=88, optimize=True)
        k = pl["kind"]
        names = ", ".join(clean_name(p["name"], 40) for p in pl["items"])
        manifest.append({"slug": pl["slug"], "kind": k, "board": pl["board"], "image": f"/pins/{pl['slug']}.jpg",
                         "link": f"https://{DOMAIN}{pl['link']}{'&' if '?' in pl['link'] else '?'}k=pin", "title": pl["title"][:100],
                         "description": beschreibung(pl),
                         "alt": f"Naschpass-Pin: {pl['title']}. Zu sehen: {names}."[:500], "stand": today.isoformat()})
    (out / "pins.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    # Tages-Varianten rendern und Feeds schreiben (ein Fehler überspringt nur den Tag, nie den Build)
    (out / "v").mkdir(exist_ok=True)
    eintraege = []
    for vp in var_plans:
        try:
            datei = f"{vp['datum'].isoformat()}-{vp['ziel']}.jpg"
            zeichne(vp).convert("RGB").save(out / "v" / datei, "JPEG", quality=88, optimize=True)
            eintraege.append(dict(feed=vp["feed"], datum=vp["datum"], ziel=vp["ziel"], datei=datei, bytes=(out / "v" / datei).stat().st_size,
                                  title=vp["title"], desc=beschreibung(vp),
                                  link=f"https://{DOMAIN}{vp['link']}{'&' if '?' in vp['link'] else '?'}k=pin"))
        except Exception as ex:
            log(f"[Pins] Variante {vp['datum']} {vp['ziel']} übersprungen ({type(ex).__name__}: {ex})")
    pfade = schreibe_feeds(out, eintraege)
    FEED_INFO.clear()
    FEED_INFO.update(feeds=pfade, varianten=sorted(eintraege, key=lambda x: x["datum"], reverse=True),
                     plan=[(today + datetime.timedelta(days=k),) + plan_tag(today + datetime.timedelta(days=k), verfuegbar) for k in range(30)])
    log(f"[Pins] Feed: {len(eintraege)} Tages-Pins in {len(pfade)} Feeds")
    log(f"[Pins] {len(manifest)} Pins: " + ", ".join(f"{k} {sum(1 for m in manifest if m['kind'] == k)}" for k in ("entdecken", "vergleich", "guenstig", "anlass", "quiz")))
    return manifest
