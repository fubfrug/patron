"""The real OIDC adapter, with a fake HTTP layer and ID tokens signed by a test key."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from patron.core.external_identity import ExternalIdentity, SignInRefusedError
from patron.core.oidc_provider import OidcProvider
from patron.core.oidc_settings import OidcSettings, provider_settings

ISSUER = "https://idp.example.org"
CLIENT_ID = "patron-client"
NONCE = "the-nonce"
REDIRECT_URI = "https://patron.example.org/accounts/oidc/callback/"
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

DISCOVERY = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/authorize",
    "token_endpoint": f"{ISSUER}/token",
    "jwks_uri": f"{ISSUER}/jwks",
}


def generic_settings(**changes: object) -> OidcSettings:
    environment = {
        "PATRON_OIDC_PROVIDER": "generic",
        "PATRON_OIDC_ISSUER": ISSUER,
        "PATRON_OIDC_CLIENT_ID": CLIENT_ID,
        "PATRON_OIDC_CLIENT_SECRET": "client-secret",
        **changes,
    }
    return provider_settings(environment)


def id_token(key: rsa.RSAPrivateKey = SIGNING_KEY, **claim_changes: object) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "subject-1",
        "iat": now,
        "exp": now + 300,
        "nonce": NONCE,
        "email": "Ana@Example.org",
        "email_verified": True,
        "groups": ["staff", "volunteers"],
        **claim_changes,
    }
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "key-1"})


class FakeHttp:
    """Answers the provider's three URLs and keeps the form each POST sent."""

    def __init__(self, token: str, issuer: str = ISSUER) -> None:
        self.token = token
        self.issuer = issuer
        self.token_form: dict[str, str] | None = None

    def __call__(self, url: str, form: dict[str, str] | None = None) -> dict[str, object]:
        if url == f"{self.issuer}/.well-known/openid-configuration":
            return {**DISCOVERY, "issuer": self.issuer}
        if url == f"{ISSUER}/jwks":
            public = jwt.algorithms.RSAAlgorithm.to_jwk(SIGNING_KEY.public_key(), as_dict=True)
            return {"keys": [{**public, "kid": "key-1", "use": "sig", "alg": "RS256"}]}
        if url == f"{ISSUER}/token":
            self.token_form = form
            return {"id_token": self.token, "token_type": "Bearer"}
        raise AssertionError(f"Unexpected URL {url}")


def identity_for(token: str, settings: OidcSettings | None = None) -> ExternalIdentity:
    provider = OidcProvider(settings or generic_settings(), FakeHttp(token))
    return provider.identity_for("a-code", REDIRECT_URI, NONCE, "a-verifier")


def test_a_valid_id_token_becomes_an_external_identity() -> None:
    assert identity_for(id_token()) == ExternalIdentity(
        issuer=ISSUER,
        subject="subject-1",
        email="Ana@Example.org",
        email_verified=True,
        directory_groups=frozenset({"staff", "volunteers"}),
        mfa=False,
    )


def test_the_code_exchange_sends_the_code_verifier_and_client_credentials() -> None:
    http = FakeHttp(id_token())
    OidcProvider(generic_settings(), http).identity_for("a-code", REDIRECT_URI, NONCE, "verifier")

    assert http.token_form == {
        "grant_type": "authorization_code",
        "code": "a-code",
        "redirect_uri": REDIRECT_URI,
        "client_id": CLIENT_ID,
        "client_secret": "client-secret",
        "code_verifier": "verifier",
    }


def test_the_authorization_url_asks_for_a_code_with_pkce_and_the_nonce() -> None:
    provider = OidcProvider(generic_settings(), FakeHttp(id_token()))

    url = provider.authorization_url(REDIRECT_URI, "the-state", NONCE, "the-challenge")

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{ISSUER}/authorize"
    assert parse_qs(parts.query) == {
        "response_type": ["code"],
        "client_id": [CLIENT_ID],
        "redirect_uri": [REDIRECT_URI],
        "scope": ["openid email profile"],
        "state": ["the-state"],
        "nonce": [NONCE],
        "code_challenge": ["the-challenge"],
        "code_challenge_method": ["S256"],
    }


@pytest.mark.parametrize(
    "bad_token",
    [
        pytest.param(id_token(key=OTHER_KEY), id="signed by another key"),
        pytest.param(id_token(aud="another-client"), id="for another client"),
        pytest.param(id_token(iss="https://evil.example.org"), id="from another issuer"),
        pytest.param(id_token(nonce="another-nonce"), id="for another sign-in"),
        pytest.param(id_token(nonce=None), id="with no nonce"),
        pytest.param(id_token(exp=int(time.time()) - 600), id="expired"),
        pytest.param(id_token(sub=None), id="with no subject"),
    ],
)
def test_a_bad_id_token_is_refused(bad_token: str) -> None:
    with pytest.raises(SignInRefusedError):
        identity_for(bad_token)


def test_an_unsigned_id_token_is_refused() -> None:
    unsigned = jwt.encode({"iss": ISSUER, "aud": CLIENT_ID, "nonce": NONCE}, None, algorithm="none")

    with pytest.raises(SignInRefusedError):
        identity_for(unsigned)


def test_the_mfa_claim_comes_from_the_amr_claim() -> None:
    assert identity_for(id_token(amr=["pwd", "mfa"])).mfa
    assert not identity_for(id_token(amr=["pwd"])).mfa


def test_a_missing_or_unverified_email_is_not_verified() -> None:
    assert not identity_for(id_token(email_verified=None)).email_verified
    assert not identity_for(id_token(email_verified=False)).email_verified
    assert not identity_for(id_token(email_verified="true")).email_verified


def test_no_groups_claim_means_no_directory_groups() -> None:
    assert identity_for(id_token(groups=None)).directory_groups == frozenset()


def test_the_groups_claim_name_is_a_setting() -> None:
    settings = generic_settings(PATRON_OIDC_GROUPS_CLAIM="roles")

    identity = identity_for(id_token(groups=None, roles=["staff"]), settings)

    assert identity.directory_groups == frozenset({"staff"})


def test_the_google_preset_needs_only_the_client() -> None:
    settings = provider_settings(
        {
            "PATRON_OIDC_PROVIDER": "google",
            "PATRON_OIDC_CLIENT_ID": CLIENT_ID,
            "PATRON_OIDC_CLIENT_SECRET": "client-secret",
        }
    )

    assert settings.name == "Google"
    assert settings.issuer == "https://accounts.google.com"


def test_the_microsoft_preset_pins_the_tenant_and_reads_the_sign_in_name() -> None:
    tenant_issuer = "https://login.microsoftonline.com/tenant-1/v2.0"
    settings = provider_settings(
        {
            "PATRON_OIDC_PROVIDER": "microsoft",
            "PATRON_OIDC_TENANT": "tenant-1",
            "PATRON_OIDC_CLIENT_ID": CLIENT_ID,
            "PATRON_OIDC_CLIENT_SECRET": "client-secret",
        }
    )
    token = id_token(
        iss=tenant_issuer, email=None, email_verified=None, preferred_username="Ana@Org.org"
    )
    provider = OidcProvider(settings, FakeHttp(token, issuer=tenant_issuer))

    identity = provider.identity_for("code", REDIRECT_URI, NONCE, "verifier")

    assert settings.name == "Microsoft"
    assert identity.email == "Ana@Org.org"
    assert identity.email_verified


def test_a_discovery_document_for_another_issuer_is_refused() -> None:
    def fetch(url: str, form: dict[str, str] | None = None) -> dict[str, object]:
        return {**DISCOVERY, "issuer": "https://evil.example.org"}

    with pytest.raises(SignInRefusedError):
        OidcProvider(generic_settings(), fetch).authorization_url(REDIRECT_URI, "s", NONCE, "c")


def test_no_provider_setting_means_oidc_is_off() -> None:
    assert provider_settings({}) is None


@pytest.mark.parametrize(
    "environment",
    [
        {"PATRON_OIDC_PROVIDER": "okta"},
        {"PATRON_OIDC_PROVIDER": "generic", "PATRON_OIDC_CLIENT_ID": "x"},
        {"PATRON_OIDC_PROVIDER": "microsoft", "PATRON_OIDC_CLIENT_ID": "x"},
    ],
    ids=["unknown provider", "generic with no issuer", "microsoft with no tenant"],
)
def test_an_incomplete_setting_stops_with_a_clear_message(environment: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="PATRON_OIDC_"):
        provider_settings(environment)


def test_the_mfa_requirement_is_a_setting() -> None:
    assert generic_settings(PATRON_OIDC_REQUIRE_MFA="true").require_mfa
    assert not generic_settings().require_mfa


def test_the_client_secret_stays_out_of_the_settings_repr() -> None:
    assert "client-secret" not in repr(generic_settings())


@pytest.mark.parametrize(
    "groups",
    [pytest.param("staff", id="a string"), pytest.param({"staff": 1}, id="an object")],
)
def test_a_groups_claim_that_is_not_a_list_is_refused(groups: object) -> None:
    with pytest.raises(SignInRefusedError):
        identity_for(id_token(groups=groups))


def test_a_groups_claim_with_a_non_string_name_is_refused() -> None:
    with pytest.raises(SignInRefusedError):
        identity_for(id_token(groups=["staff", 7]))


@pytest.mark.parametrize("amr", ["no_mfa", "mfa", {"mfa": True}, [["mfa"]]])
def test_only_an_amr_list_that_holds_mfa_counts_as_mfa(amr: object) -> None:
    assert not identity_for(id_token(amr=amr)).mfa
