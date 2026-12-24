"""Reconnecter Withings quand le refresh_token est refusé ("invalid refresh_token").

Usage :
    python3 reauth_withings.py --redirect-uri "<URL de redirection de l'app Withings>"

1. Le script ouvre la page de consentement Withings dans le navigateur.
2. Tu te connectes et tu acceptes.
3. Withings te renvoie vers l'URL de redirection avec ?code=... :
   - si elle pointe sur http://localhost:<port>/..., le script la capte tout seul ;
   - sinon, copie l'URL complète de la barre d'adresse et colle-la ici.
   Le code expire en 30 secondes : colle-la tout de suite.
4. Le nouveau refresh_token est écrit dans last_refresh_token.txt.

L'URL de redirection doit être exactement celle déclarée dans l'app sur
https://developer.withings.com/dashboard/ (sinon Withings affiche une erreur).
"""
import argparse
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from withings_mcp import CLIENT_ID, CLIENT_SECRET, http_post_form, require_credentials, save_refresh_token

AUTHORIZE_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"
SCOPE = "user.metrics"


def wait_for_local_redirect(redirect_uri):
    """Petit serveur local qui récupère l'URL de retour (redirect sur localhost)."""
    parsed = urlparse(redirect_uri)
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            captured["url"] = self.path
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Withings reconnecté, tu peux fermer cet onglet.".encode())

        def log_message(self, *args):
            pass

    server = HTTPServer((parsed.hostname, parsed.port or 80), Handler)
    while "url" not in captured:
        server.handle_request()
    return captured["url"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--redirect-uri", required=True)
    args = parser.parse_args()
    require_credentials()

    state = secrets.token_urlsafe(16)
    url = AUTHORIZE_URL + "?" + urlencode({
        "response_type": "code",
        "client_id": CLIENT_ID,
        "scope": SCOPE,
        "redirect_uri": args.redirect_uri,
        "state": state,
    })
    print("Ouverture de la page Withings :\n" + url + "\n")
    webbrowser.open(url)

    host = urlparse(args.redirect_uri).hostname
    if host in ("localhost", "127.0.0.1"):
        print("En attente du retour Withings sur", args.redirect_uri, "...")
        returned = wait_for_local_redirect(args.redirect_uri)
    else:
        returned = input("Colle ici l'URL complète après redirection : ").strip()

    query = parse_qs(urlparse(returned).query)
    if query.get("state", [None])[0] != state:
        raise SystemExit("state différent : URL d'une autre tentative ? Relance le script.")
    code = query.get("code", [None])[0]
    if not code:
        raise SystemExit(f"Pas de code dans l'URL : {returned}")

    response = http_post_form(TOKEN_URL, {
        "action": "requesttoken",
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "code": code,
        "redirect_uri": args.redirect_uri,
    })
    if response.get("status") != 0:
        raise SystemExit(f"Échange refusé par Withings : {response}")

    save_refresh_token(response["body"]["refresh_token"])
    print("OK : nouveau refresh_token enregistré. Lance ./run_withings_garmin_sync.sh pour rattraper.")


if __name__ == "__main__":
    main()
