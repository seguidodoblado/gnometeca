import json
import re

from comic_identify.ui import webfilter


def blocked(url: str) -> bool:
    """Si alguna regla de bloqueo (en su sintaxis de expresión regular) casaría con esa dirección."""
    return any(rule["action"]["type"] == "block" and re.search(rule["trigger"]["url-filter"], url)
               for rule in webfilter.rules())


def test_the_third_party_trackers_of_a_ficha_are_blocked_and_the_site_itself_is_not():
    for url in ("https://www.googletagmanager.com/gtag/js?id=AW-435585661", "https://www.google-analytics.com/collect?v=1",
                "https://region1.analytics.google.com/g/collect", "https://stats.g.doubleclick.net/j/collect",
                "https://ad.doubleclick.net/activity", "https://analytics.ahrefs.com/analytics.js",
                "https://cdn.tailwindcss.com/", "https://www.google.es/pagead/1p-user-list/435585661/",
                "https://www.google.com/ccm/collect?en=page_view",
                "https://www.tebeosfera.com/T3content/img/T3_avisos/d/j/banner.png",
                "https://www.tebeosfera.com/T3content/img/T3_instituciones/5/m/tn_logo.jpg",
                "https://www.tebeosfera.com/neko/img/awasetoco.png",
                "https://static.cloudflareinsights.com/beacon.min.js"):
        assert blocked(url), url
    for url in ("https://www.tebeosfera.com/numeros/universo_dc_1989_zinco_10.html",
                "https://www.tebeosfera.com/T3content/img/T3_numeros/1/0/portada.jpg",
                "https://www.tebeosfera.com/T3content/img/T3_numeros/r/t/batman_7_port/w-423_batman_7_port.jpeg", "https://www.tebeosfera.com/neko/js/js2.js",
                "https://fonts.googleapis.com/css?family=Open+Sans", "https://www.google.com/search?q=comics"):
        assert not blocked(url), url


def _rules_for(domain: str, kind: str) -> list[dict]:
    return [rule for rule in webfilter.rules()
            if rule["action"]["type"] == kind and rule["trigger"]["if-domain"] == [domain]]


def test_universo_marvel_loses_adsense_and_its_consent_notice_but_not_its_own_files():
    patterns = [rule["trigger"]["url-filter"] for rule in _rules_for("*universomarvel.com", "block")]
    for url in ("https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1",
                "https://googleads.g.doubleclick.net/pagead/ads", "https://fundingchoicesmessages.google.com/i/pub-1"):
        assert any(re.search(pattern, url) for pattern in patterns), url
    for url in ("https://fichas.universomarvel.com/menu.js", "http://www.universomarvel.com/fichas/portada.jpg"):
        assert not any(re.search(pattern, url) for pattern in patterns), url


def test_each_site_hides_only_its_notice_or_ad_slot_and_gcd_only_loses_its_cloudflare_beacon():
    assert [r["trigger"]["url-filter"] for r in _rules_for("*comics.org", "block")] == ["cloudflareinsights\\.com"]
    hide = [rule for rule in webfilter.rules() if rule["action"]["type"] == "css-display-none"]
    assert [(r["trigger"]["if-domain"][0], r["action"]["selector"]) for r in hide] == [
        ("*tebeosfera.com", ".cc-cookies"), ("*universomarvel.com", "ins.adsbygoogle")]
    assert {rule["action"]["type"] for rule in webfilter.rules()} == {"block", "css-display-none", "block-cookies"}


def test_only_gcd_keeps_its_cookies():
    cookies = [rule for rule in webfilter.rules() if rule["action"]["type"] == "block-cookies"]
    assert sorted(rule["trigger"]["if-domain"][0] for rule in cookies) == ["*tebeosfera.com", "*universomarvel.com"]
    assert all(rule["trigger"]["url-filter"] == ".*" for rule in cookies)   # todas las peticiones de esa web


def test_the_rules_are_valid_json_for_webkit():
    parsed = json.loads(webfilter.rules_json())
    assert isinstance(parsed, list) and len(parsed) == len(webfilter.rules())
    assert all({"trigger", "action"} <= set(rule) for rule in parsed)


def test_rules_only_use_the_regular_expression_syntax_webkit_supports():
    # WebKit rechaza toda la lista si una regla lleva alternativas («a|b»): «Disjunctions are not supported yet»
    assert all("|" not in rule["trigger"]["url-filter"] for rule in webfilter.rules())
