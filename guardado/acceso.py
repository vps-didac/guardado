"""Quién entra: solo peticiones firmadas por Cloudflare Access.

El servicio solo escucha en 127.0.0.1 y sale por el túnel, pero además comprueba
el JWT que Access añade a cada petición. Sin configuración, no entra nadie.
"""
import logging

import jwt
from starlette.responses import JSONResponse

log = logging.getLogger(__name__)


class Verificador:
    def __init__(self, dominio: str, aud: str, emails: set[str], servicios: set[str], clave=None):
        self.emisor = f"https://{dominio}" if dominio else ""
        self.aud, self.emails, self.servicios = aud, {e.lower() for e in emails}, servicios
        self._clave = clave                     # solo para los tests
        self._jwks = None

    @property
    def configurado(self) -> bool:
        return bool(self.emisor and self.aud and (self.emails or self.servicios))

    def permitido(self, token: str) -> bool:
        if not (self.configurado and token):
            return False
        try:
            clave = self._clave
            if clave is None:
                self._jwks = self._jwks or jwt.PyJWKClient(f"{self.emisor}/cdn-cgi/access/certs")
                clave = self._jwks.get_signing_key_from_jwt(token).key
            datos = jwt.decode(token, clave, algorithms=["RS256"], audience=self.aud,
                               issuer=self.emisor, options={"require": ["exp", "aud", "iss"]})
        except jwt.PyJWTError as e:
            log.warning("JWT rechazado: %s", e)
            return False
        # Una persona trae email; un service token (el Atajo) trae common_name.
        if datos.get("email"):
            return datos["email"].lower() in self.emails
        return datos.get("common_name", "") in self.servicios


class SoloAccess:
    """Middleware ASGI. /healthz es lo único abierto."""

    def __init__(self, app, verificador: Verificador):
        self.app, self.verificador = app, verificador

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/healthz":
            token = dict(scope["headers"]).get(b"cf-access-jwt-assertion", b"").decode("latin-1")
            if not self.verificador.permitido(token):
                await JSONResponse({"mensaje": "No autorizado"}, 401)(scope, receive, send)
                return
        elif scope["type"] == "websocket":
            return
        await self.app(scope, receive, send)
