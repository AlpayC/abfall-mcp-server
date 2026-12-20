"""Tests der Traegersuche.

Die Faelle hier sind keine erfundenen Beispiele: jeder einzelne ist ein Fehler,
der beim Bau aufgetreten ist. Die Ortssuche ist der Punkt, an dem dieser Server
still das Falsche tun kann - ein danebenliegender Treffer liefert klaglos den
Abfuhrkalender einer fremden Stadt.
"""

from __future__ import annotations

import pytest

from abfall_mcp_server import registry


@pytest.fixture(scope="module")
def providers():
    return registry.load()


def top_title(query: str) -> str | None:
    hits = registry.search(query, limit=1, min_score=0.5)
    return hits[0][0].title if hits else None


# --------------------------------------------------------------------------
# Datenbestand
# --------------------------------------------------------------------------


def test_registry_ist_gefuellt(providers):
    assert len(providers) > 900, "Die Registry sollte fast alle Traeger kennen."


def test_ids_sind_eindeutig(providers):
    ids = [p.id for p in providers]
    assert len(ids) == len(set(ids))


def test_alle_traeger_haben_quelle_und_titel(providers):
    for p in providers:
        assert p.source and p.title, f"unvollstaendiger Traeger: {p!r}"


# --------------------------------------------------------------------------
# Treffer, die kommen muessen
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        "Köln", "München", "Hamburg", "Berlin", "Bremen", "Dresden", "Leipzig",
        "Stuttgart", "Hannover", "Nürnberg", "Kiel", "Mainz", "Erfurt",
        "Magdeburg", "Saarbrücken", "Potsdam", "Schwerin", "Wiesbaden",
        "Düsseldorf", "Kreis Steinfurt",
    ],
)
def test_grosse_staedte_werden_gefunden(query):
    assert top_title(query) is not None, f"kein Traeger fuer {query!r}"


def test_hamburg_trotz_fehlender_laenderangabe():
    """``stadtreinigung_hamburg`` setzt weder COUNTRY noch ein Laendersuffix.

    Ohne die Auswertung der README-Laendersektion fiel das Modul komplett aus
    der deutschen Registry heraus.
    """
    assert "Hamburg" in (top_title("Hamburg") or "")


def test_flektierte_ortsnamen():
    """"Bremen" heisst beim Traeger "Bremer", "Nuernberg" wird "Nuernberger"."""
    assert "Bremer" in (top_title("Bremen") or "")


# --------------------------------------------------------------------------
# Treffer, die ausbleiben muessen
# --------------------------------------------------------------------------


def test_kein_treffer_ueber_fremde_beispielorte():
    """Regression: TEST_CASES wurden an jeden Traeger ihres Moduls gehaengt.

    Dadurch fand die Suche nach "Offenbach" den "Abfallkalender Hattingen" -
    mit Bestwertung, weil der Testfall dort als Beispielort auftauchte.
    """
    assert "Hattingen" not in (top_title("Offenbach") or "")


def test_kein_treffer_ueber_geteilte_app_id():
    """Regression: ``app_abfallplus_de`` vergibt eine App-ID an viele Staedte.

    Der Testfall "Braunschweig" landete darueber unter dem Traeger "Berlin".
    """
    assert top_title("Braunschweig") != "Berlin"


def test_kein_treffer_ueber_strassennamen():
    """Regression: "Ludwig-Ruppel-Str." im ICS-Beispiel matchte "Ludwigsburg"."""
    title = top_title("Ludwigsburg") or ""
    assert "Frankfurt" not in title


def test_aehnliche_orte_bleiben_getrennt():
    """"Aach" und "Aachen" sind verschiedene Gemeinden."""
    assert top_title("Aachen") == "Stadt Aachen"


def test_unsinn_findet_nichts():
    assert registry.search("Kleinkleckersdorf am Nirgendwo", min_score=0.5) == []


# --------------------------------------------------------------------------
# Bausteine
# --------------------------------------------------------------------------


def test_normalize_loest_umlaute_auf():
    assert registry.normalize("Müllabfuhr Köln/Süd") == "muellabfuhr koeln sued"


def test_tokens_verwerfen_allerweltswoerter():
    assert registry.tokens("Abfallwirtschaftsbetrieb Landkreis Kassel") == {"kassel"}


def test_tokens_fallen_nicht_ins_leere():
    """Heisst ein Traeger nur aus Stoppwoertern, darf nicht nichts bleiben."""
    assert registry.tokens("Stadtreinigung") == set()
    assert registry._tokens_with_stopwords("Stadtreinigung") == {"stadtreinigung"}


def test_teiltreffer_in_langem_ortsnamen_wird_gedaempft():
    """Regression: der Beispielort "Bad Kreuznach OT Bad Muenster-Ebernburg"
    liess den AWB Bad Kreuznach bei der Suche nach "Muenster" gewinnen."""
    assert top_title("Münster") == "Abfallwirtschaftsbetriebe Münster"


def test_ortsebene_im_beispiel_zaehlt_voll():
    """Beispiele nennen mehrere Ebenen; jede fuer sich muss voll zaehlen."""
    q = registry.tokens("Erfurt")
    ganz = registry._match_example(q, "Adam-Ries-Straße 5, Erfurt")
    assert ganz == 1.0


def test_generischer_stadtteil_zieht_nicht_quer():
    """Regression: der Hamburger Stadtteil "Altstadt" traf den Traeger der
    Koblenzer Altstadt. Stadtteile sind daher keine Suchbegriffe mehr."""
    from abfall_mcp_server import geo

    place = geo.Place(query="x", display_name="x", city="Hamburg", district="Altstadt")
    assert [t for t, _ in place.search_terms()] == ["Hamburg"]


def test_adressartige_beispiele_zaehlen_nicht_als_ort():
    """Regression: der Beispielort "Berliner Platz 5" liess die Suche nach
    "Berlin" die Stadtreinigung Giessen finden."""
    assert registry._is_address("Berliner Platz 5")
    assert registry._is_address("Zabelweg 1B")
    assert not registry._is_address("Emsdetten")
    assert not registry._is_address("Kreis Steinfurt")
    assert top_title("Berlin") != "Stadtreinigung Gießen"


# --------------------------------------------------------------------------
# Fremde Gemeinden, die ungefragt abgefragt wurden
#
# Gefunden mit einem Praxistest ueber 70 Rathaus-Adressen (Dezember 2026):
# Fiel der richtige Traeger aus, griff der Server zum naechsten Kandidaten
# ueber MIN_AUTO_FETCH - und der hiess oft nur aehnlich.
# --------------------------------------------------------------------------


def _wert(query: str, title: str) -> float:
    """Bester Trefferwert der Traeger mit diesem Titel."""
    werte = [registry.score(query, p) for p in registry.load() if p.title == title]
    assert werte, f"Traeger {title!r} fehlt in der Registry"
    return max(werte)


def _ungefragt(query: str, title: str) -> bool:
    from abfall_mcp_server.server import MIN_AUTO_FETCH

    return _wert(query, title) >= MIN_AUTO_FETCH


@pytest.mark.parametrize(
    ("query", "fremd", "was_schiefging"),
    [
        ("Gera", "Kreisstadt Groß-Gerau",
         "Gera lieferte den Kalender von Gross-Gerau: 'Gerau' galt als Wortstamm von 'Gera'."),
        ("Lichtenau", "Lichtenborn",
         "Chemnitz lieferte (ueber 'Lichtenau') den Kalender von Lichtenborn in der Eifel."),
        ("Mainz", "Flörsheim Am Main",
         "'Main' galt als Wortstamm von 'Mainz'."),
        ("Ludwigshafen am Rhein", "Bodman-Ludwigshafen",
         "Ludwigshafen am Rhein lieferte den Kalender von Bodman-Ludwigshafen am Bodensee."),
        ("Ulm", "Neu-Ulm",
         "Neu-Ulm liegt in Bayern und stand als Ausweich-Traeger fuer Ulm bereit."),
        ("Ludwigshafen am Rhein", "AVR Kommunal, Rhein-Neckar-Kreis",
         "Der Zusatz 'am Rhein' allein trug den Treffer."),
        ("Rhein-Kreis Neuss", "Monheim am Rhein",
         "Ueber den Rhein im Kreisnamen stand Monheim fuer Neuss zur Wahl."),
        ("Frankfurt am Main", "Frankfurt (Oder)",
         "Gleicher Name, widersprechender Zusatz - zwei verschiedene Staedte."),
        ("Weimar", "Weimarer Land",
         "Der Landkreis Weimarer Land umgibt die kreisfreie Stadt Weimar, umfasst sie aber nicht."),
        ("Landkreis Nürnberger Land", "Abfallwirtschaft Stadt Nürnberg",
         "Umgekehrt: Orte im Nuernberger Land bekamen die Stadt Nuernberg als Ausweich."),
        ("Braunschweig", "AWB Abfallwirtschaft Vechta",
         "Die 'Braunschweiger Strasse' in einem Beispielort zog Vechta heran."),
        ("Bad Kissingen", "Bad-König",
         "Allein ueber das Wort 'Bad' war Bad Koenig fuer jeden Kurort ein sicherer Kandidat."),
        ("Landkreis Weimarer Land", "Abfallwirtschaft Altenburger Land",
         "Allein ueber das Wort 'Land' passte ein anderer Landkreis."),
    ],
)
def test_aehnlicher_name_wird_nicht_ungefragt_abgefragt(query, fremd, was_schiefging):
    assert not _ungefragt(query, fremd), was_schiefging


@pytest.mark.parametrize(
    ("query", "traeger"),
    [
        # Beugung bleibt ein Treffer.
        ("Bremen", "Bremer Stadtreinigung"),
        ("Berlin", "Berliner Stadtreinigungsbetriebe"),
        # Der Ort in Klammern ist kein Zusatz, sondern der Name.
        ("Düsseldorf", "AWISTA Kommunal GmbH (Düsseldorf)"),
        ("Gottmadingen", "MZV Hegau"),
        # Ein Ortsteil im Beispiel ("Delitzsch-Beerendorf") traegt weiter.
        ("Delitzsch", "ASG Nordsachsen"),
        # Der Landkreis findet seinen Traeger ueber den vollen Kreisnamen.
        ("Landkreis Weimarer Land", "Weimarer Land"),
        ("Lahn-Dill-Kreis", "Abfallwirtschaft Lahn-Dill-Kreises"),
        ("Kreis Minden-Lübbecke", "Mühlenkreis Minden-Lübbecke"),
        ("Frankfurt (Oder)", "Frankfurt (Oder)"),
    ],
)
def test_richtige_traeger_bleiben_sicher(query, traeger):
    assert _ungefragt(query, traeger)


def test_kreisfreie_stadt_ohne_fremde_gemeinde():
    """Regression: Nominatim meldete fuer Chemnitz die Gemeinde "Lichtenau",
    deren Traeger dann mit vollem Treffer neben Chemnitz stand."""
    from abfall_mcp_server import geo

    place = geo.Place(query="x", display_name="x", city="Chemnitz", municipality="Lichtenau")
    assert [t for t, _ in place.search_terms()] == ["Chemnitz"]

    dorf = geo.Place(
        query="x", display_name="x", city="Beerendorf", municipality="Delitzsch",
        county="Nordsachsen",
    )
    assert "Delitzsch" in [t for t, _ in dorf.search_terms()]
