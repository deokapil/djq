"""IP-keyed throttling for endpoints that must limit by client, not by user.

ninja's built-in `AnonRateThrottle` skips any request with `request.auth` set,
so it would never fire on `/games/join/` (which is JWT-authed). This variant
always keys on IP.
"""
from django.http import HttpRequest
from ninja.throttling import SimpleRateThrottle


class IPRateThrottle(SimpleRateThrottle):
    scope = 'ip'

    def get_cache_key(self, request: HttpRequest):
        ident = self.get_ident(request)
        return self.cache_format % {'scope': self.scope, 'ident': ident}
