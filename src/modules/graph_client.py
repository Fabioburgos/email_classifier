# src/modules/graph_client.py (EMAIL_CLASSIFIER)

import os
import boto3
import requests
from datetime import datetime, timedelta

class GraphClient:
    def __init__(self, subscription_id: str = None):
        """
        Inicializa el cliente de Microsoft Graph.
        
        Multi-tenant mode:
            Recibe subscription_id, busca en DynamoDB las credenciales del cliente
            y las usa para autenticarse.
        
        Legacy mode (backward compatibility):
            Si no se proporciona subscription_id, lee credenciales de variables
            de entorno (comportamiento anterior).
        
        Args:
            subscription_id: ID de suscripción de Microsoft Graph (opcional)
        """
        if subscription_id:
            # MODO MULTI-TENANT: Buscar credenciales en DynamoDB
            print(f"[MULTI-TENANT] Inicializando GraphClient con subscription_id")
            self._load_credentials_from_dynamodb(subscription_id)
        else:
            # MODO LEGACY: Variables de entorno
            print("[LEGACY] Inicializando GraphClient con variables de entorno")
            self.client_id = os.environ.get('CLIENT_ID')
            self.tenant_id = os.environ.get('TENANT_ID')
            self.client_secret = os.environ.get('CLIENT_SECRET')
            self.target_user_email = os.environ.get('TARGET_USER_EMAIL')

        # Validar que tenemos credenciales
        if not (self.client_id and self.tenant_id and self.client_secret and self.target_user_email):
            raise ValueError(
                "Credenciales no configuradas. "
                "Proporciona subscription_id o configura variables de entorno."
            )
        
        # Token cache
        self._access_token = None
        self._token_expiry = None
        
        print(f"[GRAPH] Cliente inicializado para: {self.target_user_email}")

    def _load_credentials_from_dynamodb(self, subscription_id: str):
        """
        Carga credenciales del cliente desde DynamoDB usando subscription_id.
        
        Args:
            subscription_id: ID de suscripción (Primary Key de DynamoDB)
        
        Raises:
            ValueError: Si no se encuentra la suscripción o faltan campos
        """
        try:
            # Cliente DynamoDB
            dynamodb = boto3.client('dynamodb', region_name='us-east-2')
            table_name = 'MCP_ClientConfigurations'
            
            print(f"[MULTI-TENANT] Buscando en DynamoDB...")
            print(f"[MULTI-TENANT] Tabla: {table_name}")
            print(f"[MULTI-TENANT] subscription_id: {subscription_id[:40]}...")
            
            # Buscar por subscription_id (Primary Key)
            response = dynamodb.get_item(
                TableName=table_name,
                Key={'subscription_id': {'S': subscription_id}}
            )
            
            # Validar que existe
            if 'Item' not in response:
                raise ValueError(
                    f"subscription_id '{subscription_id}' no encontrado en DynamoDB.\n"
                    f"Tabla: {table_name}"
                )
            
            item = response['Item']
            
            # Extraer credenciales
            client_id = item.get('client_id', {}).get('S')
            azure_tenant_id = item.get('azure_tenant_id', {}).get('S')
            azure_client_id = item.get('azure_client_id', {}).get('S')
            azure_client_secret = item.get('azure_client_secret', {}).get('S')
            client_email = item.get('client_email', {}).get('S')
            
            # Validar que todos los campos existen
            missing_fields = []
            if not client_id:
                missing_fields.append('client_id')
            if not azure_tenant_id:
                missing_fields.append('azure_tenant_id')
            if not azure_client_id:
                missing_fields.append('azure_client_id')
            if not azure_client_secret:
                missing_fields.append('azure_client_secret')
            if not client_email:
                missing_fields.append('client_email')
            
            if missing_fields:
                raise ValueError(
                    f"Configuración incompleta en DynamoDB.\n"
                    f"subscription_id: {subscription_id}\n"
                    f"Campos faltantes: {', '.join(missing_fields)}"
                )
            
            # Asignar credenciales
            self.tenant_id = azure_tenant_id
            self.client_id = azure_client_id
            self.client_secret = azure_client_secret
            self.target_user_email = client_email
            
            print(f"[MULTI-TENANT] ✅ Credenciales cargadas para cliente: {client_id}")
            print(f"[MULTI-TENANT] Email: {client_email}")
            
        except Exception as e:
            print(f"[MULTI-TENANT] ❌ Error cargando credenciales: {e}")
            raise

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
        
        resp = requests.post(token_url, data=data, timeout=10)
        
        if resp.status_code != 200:
            raise RuntimeError(f"Error obteniendo access token: {resp.status_code} {resp.text}")
        
        token_data = resp.json()
        access_token = token_data.get("access_token")
        expires_in = int(token_data.get("expires_in", 0))
        
        if not access_token:
            raise RuntimeError("No se recibió access_token en la respuesta")
        
        # Guardar token y tiempo de expiración
        self._access_token = access_token
        self._token_expiry = datetime.utcnow() + timedelta(seconds=max(0, expires_in - 60))
        
        print(f"[GRAPH] Token de acceso obtenido exitosamente")
        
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
    
    def make_graph_request(self, endpoint, method='GET', data=None):
        """
        Realiza una solicitud a la API de Microsoft Graph.
        """
        headers = self._get_auth_headers()
        url = f'https://graph.microsoft.com/v1.0{endpoint}'

        try:
            if method.upper() == 'POST':
                response = requests.post(url, headers=headers, json=data, timeout=10)
            elif method.upper() == 'DELETE':
                response = requests.delete(url, headers=headers, timeout=10)
            elif method.upper() == 'PATCH':
                response = requests.patch(url, headers=headers, json=data, timeout=10)
            else:
                response = requests.get(url, headers=headers, timeout=10)
            
            if response.status_code in [200, 201, 204]:
                try:
                    return response.json()
                except:
                    return {"success": True}
            else:
                print(f'[GRAPH] Error en petición: {response.status_code} - {response.text}')
                return None
                
        except Exception as e:
            print(f'[GRAPH] Error en solicitud: {str(e)}')
            return None