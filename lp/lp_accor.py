"""Flux « Les prochains shows » de la landing page BtB Accor Arena (Delight).

Lit la programmation publiée sur accorarena.com (API publique du site, sans identifiant),
garde les séances à venir non annulées, range chaque spectacle dans une catégorie
et écrit docs/lp-accor.json, lu par la landing page à chaque affichage.

Catégorie, par ordre de priorité :
  1. identifiant de séance billetterie trouvé dans lp_genres_accor.json ("seances")
  2. nom du spectacle trouvé dans lp_genres_accor.json ("noms") : CLASSEMENT HUMAIN, il l'emporte toujours
  3. mémoire categories_auto.json : ce que le script a décidé lors d'un passage précédent
     (un spectacle déjà vu ne change plus de catégorie tout seul)
  4. nouveau spectacle : règle sûre d'après le sous-genre du site ; sinon, si la clé
     ANTHROPIC_API_KEY existe, proposition de Claude ; sinon « Autres » (visible dans « Tous »)
Tout ce qui n'est pas de niveau 1 ou 2 est listé dans "a_classer" (à valider par un humain).
"""
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

try:
    import requests
except ImportError:      # test local hors ligne (LP_SOURCE)
    requests = None

API = "https://www.accorarena.com/api-cms/custom/items/event"
FIELDS = ("id,uuid,status,status_code,publication_date,display_title,artist_reference,display_url,"
          "room.full_name,list_image.*,presentation_event.*,sessions.*,"
          "translations.language,translations.category,translations.sub_category,translations.url")
PARIS = ZoneInfo("Europe/Paris")
CATS = ["Pop Stars", "Rock/Metal", "Urbain moderne", "Rap/RnB", "Variété FR", "Légendes", "Sport NBA", "MMA"]
ALIAS = {"Sport Evénementiel (NBA)": "Sport NBA"}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    return re.sub(r"^PACKAGE ", "", s)


def parse_dt(x):
    return datetime.fromisoformat(x.replace("Z", "+00:00")).astimezone(PARIS)


def image(ev):
    for k in ("list_image", "presentation_event"):
        for t in ((ev.get(k) or {}).get("thumbnails") or []):
            if t.get("format") == "card_md":
                return "https://www.accorarena.com" + t["url"]
    return ""


def regle_sure(title, sub):
    """Catégorie seulement quand le sous-genre du site suffit (précision mesurée > 75 % sur 498 spectacles
    déjà classés). Les sous-genres ambigus (POP ROCK FOLK, VARIETE INTERNATIONALE, RNB...) donnent None."""
    t, s = norm(title), norm(sub)
    if re.search(r"\bNBA\b", t):
        return "Sport NBA"
    if re.search(r"\b(MMA|UFC|PFL|ARES|HEXAGONE MMA)\b", t) or s.startswith("MMA"):
        return "MMA"
    if re.search(r"\bRAP\b|HIP HOP", s):
        return "Rap/RnB"
    if re.search(r"METAL", s):
        return "Rock/Metal"
    if re.search(r"VARIETE ET CHANSON FRANC|VARIETE FRANC|CHANSON FRANC", s):
        return "Variété FR"
    if re.search(r"REGGAE|ANTILLES|CARAIBES|SALSA|AFRO", s):
        return "Urbain moderne"
    return None


AUTRES_SUBS = ("BASKET", "HANDBALL", "JUDO", "ATHLETISME", "E SPORT", "TENNIS", "GYMNASTIQUE", "KARATE", "CATCH",
               "HOCKEY", "BOXE", "RUGBY", "HUMOUR", "ONE WO MAN", "ONE W O MAN", "ELECTRONIQUE", "CLASSIQUE", "MUSIQUE DE FILM",
               "COMEDIE MUSICALE", "CABARET", "JAZZ", "GOSPEL", "SPECTACLE", "DANSE")


def hors_musique(sub):
    s = norm(sub)
    return any(k.upper() in s for k in AUTRES_SUBS)


def propose_ia(title, sub, exemples):
    """Proposition de Claude (facultatif : seulement si le secret ANTHROPIC_API_KEY existe).
    Retourne une catégorie de CATS, "Autres", ou None en cas de problème (jamais d'exception)."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        ex = "\n".join(f"- {t} => {c}" for t, c in list(exemples.items())[:80])
        prompt = (
            "Tu ranges des spectacles de l'Accor Arena (Paris) dans l'une de ces catégories : "
            + ", ".join(CATS) + ", Autres.\n"
            "Pop Stars = artistes pop actuels à grande audience ; Rock/Metal ; Urbain moderne = afro, dancehall, "
            "reggae, urbain non rap ; Rap/RnB ; Variété FR = chanson et variété françaises ; Légendes = artistes "
            "de carrière très longue (plus de 30 ans) ou mythiques ; Sport NBA ; MMA ; Autres = sport, humour, classique, "
            "électro, familial, etc.\nExemples déjà classés par l'équipe :\n" + ex +
            f"\n\nSpectacle à classer : {title} (sous-genre du site : {sub or 'inconnu'}).\n"
            "Réponds uniquement par le nom exact de la catégorie.")
        r = requests.post("https://api.anthropic.com/v1/messages",
                          headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": os.environ.get("LP_MODEL", "claude-haiku-5-5"), "max_tokens": 20,
                                "messages": [{"role": "user", "content": prompt}]}, timeout=60)
        r.raise_for_status()
        rep = r.json()["content"][0]["text"].strip().strip(".").strip()
        for c in CATS + ["Autres"]:
            if norm(rep) == norm(c):
                return c
    except Exception as e:
        print("  (proposition IA indisponible :", type(e).__name__, ")")
    return None


def main(genres_path, out_path, mem_path="lp/categories_auto.json"):
    g = json.load(open(genres_path, encoding="utf-8"))
    by_id = {k: ALIAS.get(v, v) for k, v in g.get("seances", {}).items()}
    by_name = {norm(k): ALIAS.get(v, v) for k, v in g.get("noms", {}).items()}
    names_long = sorted(by_name, key=len, reverse=True)
    mem = json.load(open(mem_path, encoding="utf-8")) if os.path.exists(mem_path) else {}
    exemples = {k: v for k, v in g.get("noms", {}).items()}

    if os.environ.get("LP_SOURCE"):                                  # test local : fichier déjà téléchargé
        rows = json.load(open(os.environ["LP_SOURCE"], encoding="utf-8"))["data"]
    else:
        for essai in range(3):
            try:
                r = requests.get(API, params={"limit": -1, "frontendClient": 1, "fields": FIELDS},
                                 headers={"User-Agent": "lp-accor/1.0"}, timeout=120)
                r.raise_for_status()
                rows = r.json()["data"]
                break
            except Exception:
                if essai == 2:
                    raise
                time.sleep(20)

    now = datetime.now(PARIS)
    today = now.date().isoformat()
    shows, a_classer = [], []
    for ev in rows:
        if ev.get("status") != "published" or (ev.get("room") or {}).get("full_name") != "Accor Arena":
            continue
        if str(ev.get("status_code") or "").upper() == "H":          # « Show annulé » sur le site
            continue
        if ev.get("publication_date") and parse_dt(ev["publication_date"]) > now:
            continue
        title = (ev.get("display_title") or ev.get("artist_reference") or "").strip()
        if not title or "PARKING" in norm(title):
            continue
        ses = [s for s in (ev.get("sessions") or [])
               if s.get("status") == "published" and s.get("date") and not s.get("cancelled_date_announcement")
               and not (s.get("publication_date") and parse_dt(s["publication_date"]) > now)]
        dates = sorted({parse_dt(s["date"]).date().isoformat() for s in ses})
        dates = [d for d in dates if d >= today]
        if not dates:
            continue
        fr = next((t for t in ev.get("translations") or [] if t.get("language") == "fr"), {})
        url = fr.get("url") or ""
        link = "https://www.accorarena.com/fr/" + url if url else "https://www.accorarena.com/fr/programmation"

        cat, how = None, ""
        ids = {str(s.get("session")) for s in ses if s.get("session")}
        found = [by_id[i] for i in ids if i in by_id]
        if found:
            cat, how = max(set(found), key=found.count), "seance"
        else:
            n = norm(title)
            hit = by_name.get(n) and n
            if not hit:
                hit = next((k for k in names_long if len(k) >= 4 and (n.startswith(k + " ") or k.startswith(n + " "))), None)
            if hit:
                cat, how = by_name[hit], "nom"
        if not cat:
            n = norm(title)
            m = mem.get(n) or next((v for v in mem.values() if str(ev.get("id")) in v.get("ids", [])), None)
            retry_ia = bool(m) and m.get("o") == "defaut" and bool(os.environ.get("ANTHROPIC_API_KEY"))
            if m and not retry_ia:
                cat, how = m["c"], m["o"]
            else:
                sub = fr.get("sub_category")
                cat = regle_sure(title, sub)
                how = "regle"
                if not cat and hors_musique(sub):
                    cat, how = "Autres", "regle"
                if not cat:
                    cat, how = propose_ia(title, sub, exemples), "ia"
                if not cat:
                    cat, how = "Autres", "defaut"
                mem[n] = {"t": title, "c": cat, "o": how, "ids": sorted({str(ev.get("id"))}), "vu": today}
            if how != "regle" or cat != "Autres":
                a_classer.append(f"{title} ({dates[0]}) -> {cat} [{ {'regle':'règle du sous-genre','ia':'proposition IA','defaut':'non classé'}[how] } ; sous-genre du site : {fr.get('sub_category') or '-'}]")
        shows.append({"t": title, "c": cat, "s": dates, "l": link, "i": image(ev), "auto": how in ("regle", "ia", "defaut")})

    shows.sort(key=lambda x: (x["s"][0], x["t"]))
    if len(shows) < 10:
        sys.exit(f"Seulement {len(shows)} spectacles : flux non remplacé (API du site incomplète ?)")
    out = {"maj": now.isoformat(timespec="minutes"), "categories": CATS, "shows": shows, "a_classer": a_classer}
    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(mem, open(mem_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(f"{len(shows)} spectacles à venir, {len(a_classer)} classés automatiquement")
    for x in a_classer:
        print("  à vérifier :", x)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "lp_genres_accor.json",
         sys.argv[2] if len(sys.argv) > 2 else "docs/lp-accor.json",
         sys.argv[3] if len(sys.argv) > 3 else "lp/categories_auto.json")
