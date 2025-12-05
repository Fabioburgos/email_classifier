# src/modules/graph_client.py -> 'Cliente base para Microsoft Graph'

import os
import requests
from datetime import datetime, timedelta

class GraphClient:
    def __init__(self):
        self.client_id = os.environ.get('CLIENT_ID')
        self.tenant_id = os.environ.get('TENANT_ID')
        self.client_secret = os.environ.get('CLIENT_SECRET')
        self.target_user_email = os.environ.get('TARGET_USER_EMAIL')

        if not (self.client_id and self.tenant_id and self.client_secret and self.target_user_email):
            raise ValueError("CLIENT_ID, TENANT_ID, CLIENT_SECRET y TARGET_USER_EMAIL deben estar configurados en las variables de entorno")
        
        # Token (cache)
        self._access_token = None
        self._token_expiry = None

    def _get_access_token(self):
        """
        Obtiene un token de acceso de Microsoft Graph.
        (Se reusa el token si no ha expirado)
        """
        if self._access_token and self._token_expiry and datetime.utcnow() < self._token_expiry:
            return self._access_token
        
        token_url = f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "scope": "https://graph.microsoft.com/.default",
            "grant_type": "client_credentials"
        }
        resp = requests.post(token_url, data = data)
        if resp.status_code != 200:
            raise RuntimeError(f"Error obteniendo access token: {resp.status_code} {resp.text}")
        
        token_data = resp.json()
        access_token = token_data.get("access_token")
        expires_in = int(token_data.get("expires_in", 0))
        if not access_token:
            raise RuntimeError("No se recibió access_token en la respuesta")
        
        # Guardar token y tiempo de expiración
        self._access_token = access_token
        self._token_expiry = datetime.utcnow() + timedelta(seconds = max(0, expires_in - 60))
        return self._access_token
    
    def _get_auth_headers(self):
        """
        Obtiene los encabezados de autorización para las solicitudes a la API de Microsoft Graph.
        """
        token = self._get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Prefer": 'IdType="ImmutableId"'
        }
    
    def make_graph_request(self, endpoint, method = 'GET', data = None):
        """
        Realiza una solicitud a la API de Microsoft Graph.
        """
        headers = self._get_auth_headers()
        url = f'https://graph.microsoft.com/v1.0{endpoint}'

        try:
            if method.upper() == 'POST':
                response = requests.post(url, headers = headers, json = data, timeout = 10)
            elif method.upper() == 'DELETE':
                response = requests.delete(url, headers = headers, timeout = 10)
            elif method.upper() == 'PATCH':
                response = requests.patch(url, headers = headers, json = data, timeout = 10)
            else:
                response = requests.get(url, headers = headers, timeout = 10)
            
            if response.status_code in [200, 201, 204]:
                try:
                    return response.json()
                except:
                    return {"success": True}
            else:
                print(f'Error en petición Graph: {response.status_code} - {response.text}')
                return None
        except Exception as e:
            print(f'Error en hacer_peticion_graph: {str(e)}')
            return None