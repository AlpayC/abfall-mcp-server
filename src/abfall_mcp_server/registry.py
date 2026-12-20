"""Registry aller deutschen Entsorgungstraeger.

Ein *Provider* ist genau ein Entsorgungstraeger (Landkreis, Stadt, AWB) mit
den Argumenten, die ihn im zugehoerigen WCS-Source-Modul identifizieren.
Ein Source-Modul faechert sich dabei oft in viele Provider auf: ``abfall_io``
allein bedient 41, ``app_abfallplus_de`` 145.

Die Registry wird per ``scripts/build_registry.py`` nach ``data/providers.json``
gebaut und zur Laufzeit nur noch gelesen, damit der Serverstart nicht 147
Module importieren muss.
"""

from __future__ import annotations

import functools
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[2] / "data" / "providers.json"


@dataclass
class ArgSpec:
    """Ein Konstruktor-Argument eines Source-Moduls."""

    name: str
    required: bool
    label: str | None = None  # deutschsprachiges Label laut PARAM_TRANSLATIONS
    default: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class Provider:
    """Ein Entsorgungstraeger."""

    id: str
    source: str
    title: str
    country: str = "de"
    url: str | None = None
    default_args: dict = field(default_factory=dict)
    arg_specs: list[ArgSpec] = field(default_factory=list)
    #: Argumente, die der Nutzer/Resolver noch liefern muss.
    open_args: list[str] = field(default_factory=list)
    #: Vollstaendige, sofort abfragbare Beispielkonfigurationen (v.a. ICS).
    examples: list[dict] = field(default_factory=list)
    doc: str | None = None

    def as_dict(self) -> dict:
        d = asdict(self)
        d["arg_specs"] = [a.as_dict() for a in self.arg_specs]
        return {k: v for k, v in d.items() if v not in (None, [], {})}

    @classmethod
    def from_dict(cls, d: dict) -> Provider:
        d = dict(d)
        d["arg_specs"] = [ArgSpec(**a) for a in d.get("arg_specs", [])]
        return cls(**d)

    def summary(self) -> dict:
        """Kompakte Darstellung fuer Tool-Antworten."""
        out = {"id": self.id, "traeger": self.title, "source": self.source}
        if self.url:
            out["web"] = self.url
        if self.open_args:
            out["benoetigt"] = self.open_args
        if self.examples:
            out["beispiel_orte"] = [e["name"] for e in self.examples[:8]]
        return out


# --------------------------------------------------------------------------
# Normalisierung & Suche
# --------------------------------------------------------------------------

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})

#: Woerter, die in fast jedem Traegernamen vorkommen und daher nichts
#: unterscheiden - sie wuerden die Suche sonst voellig verrauschen.
STOPWORDS = frozenset(
    # Betriebsformen und Rechtsformen
    "abfall abfallwirtschaft abfallwirtschaftsbetrieb abfallentsorgung "
    "abfallbetrieb abfallzweckverband entsorgung entsorgungsbetrieb "
    "entsorgungsbetriebe wirtschaftsbetrieb wirtschaftsbetriebe "
    "umweltbetrieb umweltbetriebe eigenbetrieb zweckverband verband "
    "gmbh mbh kg ag ohg gbr co kgaa aoer ar "
    # Verwaltungsebenen
    "stadt stadtreinigung gemeinde markt kreis kreises landkreis landkreises kreisstadt "
    "stadtverwaltung verbandsgemeinde samtgemeinde amt bezirk region "
    "staedteregion land "
    # Fuellwoerter und Produktnamen
    "der die das und von im am an fuer "
    "app kalender abfallkalender muellkalender abfuhrkalender "
    # Strassenbestandteile - sie stehen in ICS-Beispielen und sagen
    # ueber den Ort nichts aus
    "strasse str strassen weg platz allee ring gasse damm ufer chaussee".split()
)


def normalize(text: str) -> str:
    """Kleinschreibung, Umlaute aufgeloest, nur Buchstaben/Ziffern/Leerzeichen."""
    text = text.lower().translate(_UMLAUTS)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def tokens(text: str) -> set[str]:
    """Bedeutungstragende Tokens eines Traeger- oder Ortsnamens."""
    return {t for t in normalize(text).split() if len(t) > 2 and t not in STOPWORDS}


def _tokens_with_stopwords(text: str) -> set[str]:
    return {t for t in normalize(text).split() if len(t) > 2}


def _common_prefix_len(a: str, b: str) -> int:
    n = 0
    for ca, cb in zip(a, b):
        if ca != cb:
            break
        n += 1
    return n


#: Endungen, um die ein Traegername einen Ortsnamen verlaengert: "Bremer",
#: "Nuernberger", "Muensters". Was darueber hinausgeht, ist ein anderer Ort.
_BEUGUNG = frozenset({"er", "ern", "ers", "s", "es", "n", "en"})


def _token_score(qt: str, candidates: set[str]) -> float:
    """Wie gut ein einzelnes Suchtoken auf eine Tokenmenge passt.

    Deutsche Traegernamen flektieren den Ortsnamen gern ("Bremen" ->
    "Bremer Stadtreinigung", "Frankfurt" -> "FES Frankfurter ..."), deshalb
    zaehlt neben dem exakten Treffer auch ein gemeinsamer Wortstamm - aber
    nur, wenn sich die Woerter bloss in einer Beugungsendung unterscheiden.
    Ohne diese Bedingung lieferte Gera den Kalender von Gross-Gerau, Chemnitz
    (ueber "Lichtenau") den von Lichtenborn und Mainz stand neben "Offenbach
    am Main" zur Wahl.
    """
    if qt in candidates:
        return 1.0
    best = 0.0
    for cand in candidates:
        shorter, longer = min(len(qt), len(cand)), max(len(qt), len(cand))
        if shorter < 4:
            continue
        # Das kuerzere Wort muss den Grossteil des laengeren ausmachen, sonst
        # matcht der Strassenname "Ludwig-Ruppel-Str." auf "Ludwigsburg" und
        # "Aach" auf "Aachen" - zwei verschiedene Orte.
        if shorter / longer < 0.7:
            continue
        if cand.startswith(qt) or qt.startswith(cand):
            if _rest(qt, cand) in _BEUGUNG:
                best = max(best, 0.9)
            continue
        common = _common_prefix_len(qt, cand)
        # "Bremen"/"Bremer", "Goettingen"/"Goettinger": nur die letzten ein,
        # zwei Buchstaben weichen ab.
        if common >= 5 and len(qt) - common <= 2 and len(cand) - common <= 2:
            best = max(best, 0.75)
    return best


def _rest(a: str, b: str) -> str:
    """Was das laengere Wort ueber das kuerzere hinaus anhaengt."""
    return a[len(b):] if len(a) > len(b) else b[len(a):]


#: Ein Ortszusatz in Worten: "Frankfurt am Main", "Freiburg im Breisgau".
_ZUSATZ_WORT = re.compile(r"\s+(?:am|an der|an|im|in der|ob der|bei)\s+(.+)$", re.IGNORECASE)

#: Ein Ortszusatz in Klammern: "Halle (Saale)", "Frankfurt (Oder)".
_ZUSATZ_KLAMMER = re.compile(r"\s*\(([^)]*)\)")

#: Teiltreffer - auf einen Bindestrich-Namen, einen Zusatz oder ein "-er
#: Land" - zaehlen so viel, dass der Traeger noch zur Auswahl steht, aber
#: nicht mehr ungefragt abgefragt wird.
_TEILTREFFER = 0.6

#: Ein nach der Stadt benannter Landkreis: "Weimarer Land".
_UMLAND = re.compile(r"\b[^\W\d_]+er\s+Land\b", re.IGNORECASE)

#: Ein Bindestrich-Name aus mindestens zwei Woertern: "Bodman-Ludwigshafen".
_BINDESTRICH = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)+")


def _kern_und_zusatz(text: str) -> tuple[str, set[str]]:
    """Trennt eine Anfrage in Kern und Zusatz-Tokens."""
    zusatz: set[str] = set()
    for rx in (_ZUSATZ_WORT, _ZUSATZ_KLAMMER):
        for m in rx.finditer(text):
            zusatz |= tokens(m.group(1))
        text = rx.sub("", text)
    return text, zusatz


def _zusatz_im_namen(text: str) -> tuple[str, set[str]]:
    """Zusatz eines Traeger- oder Beispielnamens.

    Strenger als bei der Anfrage: Klammern in Traegernamen sind meist
    Kuerzel oder Produkte ("(MyMuell App)", "(EBU)") oder nennen gerade den
    Ort ("AWISTA Kommunal GmbH (Duesseldorf)"). Als Zusatz zaehlt daher nur
    die Form in Worten. Der Text ohne Zusatz kommt mit zurueck - aber nur,
    wenn ausserhalb des Zusatzes noch ein Name uebrig bleibt.
    """
    zusatz: set[str] = set()
    for m in _ZUSATZ_WORT.finditer(text):
        zusatz |= tokens(m.group(1))
    rest = _ZUSATZ_WORT.sub(" ", text)
    return (rest, zusatz) if tokens(rest) else (text, set())


def _klammerort(text: str) -> set[str]:
    """Ein einzelnes Wort in Klammern, das wie ein Ortszusatz aussieht.

    Nur fuer den Widerspruchs-Check: "Frankfurt (Oder)" ist nicht Frankfurt
    am Main. Kuerzel in Grossbuchstaben ("(EBU)") zaehlen nicht.
    """
    out: set[str] = set()
    for m in _ZUSATZ_KLAMMER.finditer(text):
        inhalt = m.group(1).strip()
        if " " not in inhalt and not inhalt.isupper():
            out |= tokens(inhalt)
    return out


def _match(
    q: set[str],
    text: str,
    kern: set[str] | None = None,
    exakt: frozenset[str] = frozenset(),
    *,
    bindestrich: bool = True,
) -> float:
    """Passung einer Suchtokenmenge auf einen Namen.

    Blend aus bestem Einzeltreffer und Mittelwert: Traegernamen lassen
    Zusaetze der Nutzereingabe regelmaessig weg ("Frankfurt am Main" ->
    "FES Frankfurter Entsorgungs- und Service GmbH"), ein reiner Mittelwert
    wuerde solche Treffer unter den Tisch fallen lassen. Der Mittelwert-
    Anteil haelt gleichzeitig mehrwortige Anfragen praezise.

    ``kern`` sind die Tokens ohne Ortszusatz. Nur sie duerfen den besten
    Einzeltreffer stellen: ueber "am Rhein" allein fand Ludwigshafen den
    Rhein-Neckar-Kreis und Monheim am Rhein.

    ``exakt`` sind Tokens, die nur woertlich zaehlen, ohne Wortstamm: das
    Adjektiv in "Nuernberger Land" meint den Landkreis, nicht die Stadt.

    ``bindestrich`` schaltet die Regel fuer Bindestrich-Namen ab. Beispielorte
    brauchen das: dort steht vorn meist die Stadt selbst ("Delitzsch-
    Beerendorf" ist ein Ortsteil von Delitzsch), und ``_coverage`` daempft
    Teiltreffer ohnehin.
    """
    cand = tokens(text) or _tokens_with_stopwords(text)
    if not cand:
        return 0.0

    # Widersprechende Zusaetze heissen verschiedene Orte: Frankfurt (Oder)
    # ist nicht Frankfurt am Main.
    zusatz_q = q - kern if kern else set()
    frei_text, zusatz_c = _zusatz_im_namen(text)
    zusatz_c |= _klammerort(text)
    if zusatz_q and zusatz_c and not zusatz_q & zusatz_c:
        return 0.0

    # Ab hier wird aus ``frei_text`` alles entfernt, was nur als Teiltreffer
    # zaehlen darf. Der Zusatz im Namen ist schon heraus: ueber "Rhein-Kreis
    # Neuss" stand sonst "Ludwigshafen am Rhein" fuer Neuss zur Wahl.

    # "Weimarer Land", "Chemnitzer Land": der Landkreis um die kreisfreie
    # Stadt herum, nicht die Stadt selbst. Orte darin finden ihn ueber den
    # Kreisnamen, der das Adjektiv woertlich mitbringt.
    for m in _UMLAND.finditer(frei_text):
        if not tokens(m.group(0)) & q:
            frei_text = frei_text.replace(m.group(0), " ")
    # Ein Bindestrich-Name, von dem die Anfrage nur einen Teil trifft, ist
    # ein anderer Ort oder ein Landkreis: "Bodman-Ludwigshafen" liegt am
    # Bodensee, "Neu-Ulm" in Bayern.
    for m in _BINDESTRICH.finditer(text) if bindestrich else ():
        teile = tokens(m.group(0))
        if len(teile) >= 2 and not all(_token_score(t, q) > 0 for t in teile):
            frei_text = frei_text.replace(m.group(0), " ")
    frei = tokens(frei_text) if tokens(text) else cand

    def wert(qt: str, menge: set[str]) -> float:
        if qt in exakt:
            return 1.0 if qt in menge else 0.0
        return _token_score(qt, menge)

    per_token = {qt: max(wert(qt, frei), _TEILTREFFER * wert(qt, cand)) for qt in q}
    tragend = [per_token[qt] for qt in (kern & q if kern else q)] or list(per_token.values())
    return 0.7 * max(tragend) + 0.3 * (sum(per_token.values()) / len(per_token))


#: Wie stark ein Beispieltreffer mindestens noch zaehlt, wenn die Anfrage nur
#: einen kleinen Teil des Namens abdeckt.
_COVERAGE_FLOOR = 0.35


def _coverage(q: set[str], text: str) -> float:
    """Wie viel des Beispielnamens die Anfrage ueberhaupt abdeckt.

    Ein Treffer auf einem Bruchteil eines langen Namens ist schwaechere
    Evidenz als einer auf dem ganzen Namen: "Bad Kreuznach OT Bad
    Muenster-Ebernburg" enthaelt "Muenster", und ohne Daempfung schlug der
    AWB Bad Kreuznach damit die Abfallwirtschaftsbetriebe Muenster.
    """
    cand = tokens(text) or _tokens_with_stopwords(text)
    if not cand:
        return 1.0
    matched = sum(1 for c in cand if _token_score(c, q) > 0)
    return _COVERAGE_FLOOR + (1 - _COVERAGE_FLOOR) * (matched / len(cand))


#: Ein Beispielteil, der auf eine Hausnummer endet, ist eine Adresse.
_LOOKS_LIKE_ADDRESS = re.compile(r"\d+\s*[a-z]?$")


def _is_address(part: str) -> bool:
    """Ist dieser Beispielteil eine Strassenadresse statt eines Ortsnamens?

    Viele Beispiele sind Testadressen ("Berliner Platz 5", "Zabelweg 1B").
    Nach dem Entfernen der Stoppwoerter bleibt davon ein Wort uebrig, das
    aussieht wie ein Ortsname - die Suche nach "Berlin" fand so die
    Stadtreinigung Giessen. Der zugehoerige Ort steht, wenn ueberhaupt, in
    einem eigenen Abschnitt ("Adam-Ries-Strasse 5, Erfurt") und bleibt
    dadurch erhalten.
    """
    return bool(_LOOKS_LIKE_ADDRESS.search(normalize(part)))


#: Woerter, an denen man einen Strassennamen erkennt.
_STRASSENWORTE = frozenset(
    "strasse str weg platz allee ring gasse damm ufer chaussee".split()
)


def _ist_strasse(part: str) -> bool:
    """Ist dieser Beispielteil eine nach einem Ort benannte Strasse?

    Regression: "Braunschweiger Strasse" in den Beispielen des AWB Vechta
    und des Landkreises Helmstedt liess beide fuer Braunschweig antreten.
    Erkannt wird nur genau diese Form - Adjektiv plus Strassenwort -, denn
    "Guestrow Werlestrasse" nennt vorn den Ort und muss ihn behalten.
    Bewusst getrennt von ``_is_address``: die wirkt auch beim Bau der
    Registry, diese Pruefung nur bei der Suche.
    """
    worte = normalize(part).split()
    return len(worte) == 2 and worte[0].endswith("er") and worte[1] in _STRASSENWORTE


def _match_example(
    q: set[str], name: str, kern: set[str] | None = None, exakt: frozenset[str] = frozenset()
) -> float:
    """Bewertet einen Beispielort.

    Beispiele nennen oft mehrere Verwaltungsebenen auf einmal ("Landkreis
    Prignitz, Gemeinde Karstaedt, Bluethen"). Jede Ebene wird einzeln
    bewertet, damit die Suche nach "Karstaedt" einen vollen Treffer bekommt
    statt nur ein Drittel - und ein Ortsname, der bloss als Wortbestandteil
    eines laengeren Namens vorkommt, trotzdem gedaempft bleibt.
    """
    best = 0.0
    for part in (p.strip() for p in name.split(",")):
        if part and not _is_address(part) and not _ist_strasse(part):
            best = max(best, _match(q, part, kern, exakt, bindestrich=False) * _coverage(q, part))
    return best


def score(query: str, provider: Provider) -> float:
    """Wie gut passt ``query`` (Ortsname o.ae.) auf diesen Traeger?

    Bewertet wird gegen Titel und Beispielorte. Beispielorte wiegen leicht
    schwerer - dort stehen die tatsaechlich bedienten Gemeinden, waehrend der
    Titel oft nur den Landkreis oder den Betreibernamen nennt.
    """
    q = tokens(query) or _tokens_with_stopwords(query)
    if not q:
        return 0.0

    title_norm = normalize(provider.title)
    if normalize(query) == title_norm:
        return 1.0

    kern = tokens(_kern_und_zusatz(query)[0]) or None
    exakt = frozenset(t for m in _UMLAND.finditer(query) for t in tokens(m.group(0)))

    best = _match(q, provider.title, kern, exakt) * 0.9
    for ex in provider.examples:
        best = max(best, _match_example(q, ex["name"], kern, exakt))
        if best >= 1.0:
            return 1.0

    # Teilstring-Treffer fangen Faelle wie "Koeln" in "Koeln-Muelheim" ab.
    if best < 0.55:
        nq = normalize(query)
        if len(nq) > 3 and nq in title_norm:
            best = 0.55
    return best


# --------------------------------------------------------------------------
# Laden
# --------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def load(path: Path | None = None) -> list[Provider]:
    """Laedt die gebaute Registry."""
    p = path or DATA_FILE
    if not p.is_file():
        raise FileNotFoundError(
            f"Registry fehlt: {p}. Bitte 'uv run python scripts/build_registry.py' "
            "ausfuehren."
        )
    raw = json.loads(p.read_text(encoding="utf-8"))
    return [Provider.from_dict(d) for d in raw["providers"]]


@functools.lru_cache(maxsize=1)
def by_id() -> dict[str, Provider]:
    return {p.id: p for p in load()}


def get(provider_id: str) -> Provider | None:
    return by_id().get(provider_id)


def search(query: str, limit: int = 10, min_score: float = 0.3) -> list[tuple[Provider, float]]:
    """Volltextsuche ueber Traegernamen und deren Beispielorte."""
    hits = []
    for p in load():
        s = score(query, p)
        if s >= min_score:
            hits.append((p, s))
    hits.sort(key=lambda t: (-t[1], t[0].title))
    return hits[:limit]


def save(providers: list[Provider], path: Path | None = None) -> Path:
    p = path or DATA_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "count": len(providers),
        "providers": [pr.as_dict() for pr in providers],
    }
    p.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=False),
        encoding="utf-8",
    )
    return p
