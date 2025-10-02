# src/modules/email_operations.py -> 'Operaciones básicas de email'

import base64
import requests
from .graph_client import GraphClient
from .email_search import EmailSearch
from .folder_manager import FolderManager

class EmailOperations:
    def __init__(self):
        self.graph_client = GraphClient()
        self.email_search = EmailSearch()
        self.folder_manager = FolderManager()

    def get_full_email(self, message_id):
        """
        Obtiene todos los datos del email incluyendo attachments.
        """
        try:
            message_data =  self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/messages/{message_id}?$expand=attachments'
            )

            if not message_data:
                print(f'No se pudo obtener el email {message_id}')
                return None
            
            # Obtener attachments por separado si no vinieron en el expand
            attachments_data = []

            if 'attachments' not in message_data or not message_data['attachments']:
                attachments_response = self.graph_client.make_graph_request(
                    f'/users/{self.graph_client.target_user_email}/messages/{message_id}/attachments'
                )
                
                if attachments_response and 'value' in attachments_response:
                    attachments_data = attachments_response['value']
            else:
                attachments_data = message_data.get('attachments', [])

            return {
                'message': message_data,
                'attachments': attachments_data
            }
        
        except Exception as e:
            print(f'Error obteniendo email completo: {str(e)}')
            return None
    
    def get_email_as_base64(self, message_id):
        """
        Obtiene el archivo .eml completo del correo en formato base64.
        """
        try:
            print(f"Obteniendo .eml para mensaje: {message_id}")

            # Graph API endpoint para obtener el contenido MIME completo
            endpoint = f'/users/{self.graph_client.target_user_email}/messages/{message_id}/$value'

            # Hacer la petición directamente usando requests para obtener bytes
            url = f'https://graph.microsoft.com/v1.0{endpoint}'
            headers = self.graph_client._get_auth_headers()

            response = requests.get(url, headers = headers, timeout = 30)
            print(f"Response status para .eml: {response.status_code}")

            if response.status_code == 200:
                eml_bytes = response.content
                print(f"EML obtenido: {len(eml_bytes)} bytes")
                
                # Convertir a base64
                eml_base64 = base64.b64encode(eml_bytes).decode('utf-8')
                print(f"EML en base64: {len(eml_base64)} caracteres")
                
                return eml_base64
            else:
                print(f"Error obteniendo .eml: {response.status_code} - {response.text}")
                return None
            
        except requests.exceptions.RequestException as e:
            print(f"Error de conexión obteniendo .eml: {str(e)}")
            return None
        except Exception as e:
            print(f"Error inesperado obteniendo .eml: {str(e)}")
            return None
    
    def move_email_to_folder(self, message_id, folder_id):
        """
        Mueve un email a la carpeta especificada.
        """
        try:
            print(f'Moviendo email {message_id} a carpeta {folder_id}...')

            move_data = {
                "destinationId": folder_id
            }

            result = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/messages/{message_id}/move', 
                method = 'POST', 
                data = move_data
            )

            if result is not None:
                nuevo_id = result.get('id', message_id)  # Fallback al ID original si no hay nuevo
                
                print(f'Email movido exitosamente:')
                print(f'ID original: {message_id}')
                print(f'ID nuevo: {nuevo_id}')
                
                return {
                    'success': True,
                    'id_original': message_id,
                    'id_nuevo': nuevo_id,
                    'folder_destino': folder_id
                }
            else:
                print(f'Error moviendo email {message_id}')
                return {
                    'success': False,
                    'id_original': message_id,
                    'error': 'Error en la petición de movimiento'
                }
                
        except Exception as e:
            print(f'Error moviendo email: {str(e)}')
            return {
                'success': False,
                'id_original': message_id,
                'error': str(e)
            }
    
    def move_email_with_enhanced_validation(self, message_id, target_folder_id):
        """
        Mueve un email a la carpeta objetivo con validación mejorada.
        """
        try:
            print(f'Ejecutando movimiento mejorado: {message_id} -> {target_folder_id}')
            
            # Datos para el movimiento
            move_data = {"destinationId": target_folder_id}
            
            url = f'https://graph.microsoft.com/v1.0/users/{self.graph_client.target_user_email}/messages/{message_id}/move'
            
            print(f'URL: {url}')
            print(f'Data: {move_data}')

            headers = self.graph_client._get_auth_headers()
            response = requests.post(url, headers = headers, json = move_data, timeout = 30)
            
            print(f'Response status: {response.status_code}')
            print(f'Response text: {response.text[:500]}...' if len(response.text) > 500 else response.text)
            
            if response.status_code in [200, 201]:
                # Movimiento exitoso, validar que realmente se movió
                import time
                time.sleep(2)  # Esperar más tiempo para que se propague el cambio
                
                # Verificar nueva ubicación usando búsqueda mejorada
                verification = self.email_search.validate_message_exists_enhanced(message_id)
                if verification:
                    new_folder_id = verification['current_folder_id']
                    if new_folder_id == target_folder_id:
                        print(f'Movimiento verificado exitosamente')
                        return {
                            'success': True,
                            'message': 'Movimiento exitoso y verificado',
                            'old_folder': 'previous_location',
                            'new_folder': target_folder_id,
                            'verification_method': verification['search_method']
                        }
                    else:
                        print(f'Movimiento realizado pero email está en carpeta diferente: {new_folder_id}')
                        return {
                            'success': False,
                            'error': f'Email en carpeta inesperada: {new_folder_id}',
                            'expected_folder': target_folder_id,
                            'actual_folder': new_folder_id,
                            'verification_method': verification['search_method']
                        }
                else:
                    # No se pudo verificar, pero el API retornó éxito
                    print(f'Movimiento exitoso según API, pero no se pudo verificar')
                    return {
                        'success': True,
                        'message': 'Movimiento exitoso según API',
                        'warning': 'No se pudo verificar nueva ubicación con búsqueda mejorada'
                    }
            else:
                error_detail = f'HTTP {response.status_code}: {response.text}'
                print(f'Error en movimiento: {error_detail}')
                return {
                    'success': False,
                    'error': error_detail,
                    'status_code': response.status_code
                }
                    
        except requests.exceptions.RequestException as e:
            error_msg = f'Error de conexión: {str(e)}'
            print(f'{error_msg}')
            return {
                'success': False,
                'error': error_msg
            }
        except Exception as e:
            error_msg = f'Error inesperado: {str(e)}'
            print(f'{error_msg}')
            return {
                'success': False,
                'error': error_msg
            }
    
    def move_email_to_improved_hil(self, message_id):
        """
        Versión mejorada de mover_email_a_hil que usa búsqueda paginada.
        """
        try:
            print(f"=== MOVIMIENTO A HIL MEJORADO ===")
            print(f"Message ID: {message_id}")
            
            # 1. Forzar obtención del token si no existe
            if not self.graph_client._access_token:
                print("Token no presente, obteniendo token...")
                try:
                    self.graph_client._get_access_token()
                    print(f"Token obtenido: {bool(self.graph_client._access_token)}")
                except Exception as e:
                    return {
                        'success': False,
                        'error': f'Error obteniendo token: {str(e)}',
                        'message_id': message_id,
                        'details': 'Verificar CLIENT_ID, CLIENT_SECRET, TENANT_ID'
                    }
            
            # 2. Validar que el mensaje existe usando búsqueda mejorada
            message_info = self.email_search.validate_message_exists_enhanced(message_id)
            if not message_info:
                return {
                    'success': False,
                    'error': 'Mensaje no encontrado con búsqueda exhaustiva',
                    'message_id': message_id,
                    'search_methods_tried': ['direct', 'folder_pagination', 'global_filter']
                }
            
            print(f'Mensaje encontrado con método: {message_info["search_method"]}')
            
            # 3. Obtener/crear carpeta HIL
            hil_folder_id = self.folder_manager.get_or_create_hil_folder()
            if not hil_folder_id:
                return {
                    'success': False,
                    'error': 'No se pudo obtener/crear carpeta HIL',
                    'message_id': message_id
                }
            
            print(f'Carpeta HIL ID: {hil_folder_id}')
            
            # 4. Verificar si ya está en HIL
            current_folder_id = message_info['current_folder_id']
            if current_folder_id == hil_folder_id:
                print(f'Email ya está en carpeta HIL')
                return {
                    'success': True,
                    'message': 'Email ya estaba en carpeta HIL',
                    'message_id': message_id,
                    'action': 'already_in_hil',
                    'email_info': {
                        'subject': message_info['subject'],
                        'from': message_info['sender']
                    },
                    'search_method': message_info['search_method']
                }
            
            # 5. Realizar el movimiento con validación completa
            print(f'Moviendo email de carpeta {current_folder_id} a HIL {hil_folder_id}')
            print(f'Email encontrado originalmente en: {message_info.get("found_in_folder", "carpeta desconocida")}')
            
            move_result = self.move_email_with_enhanced_validation(message_id, hil_folder_id)
            
            if move_result['success']:
                print(f'Email movido exitosamente a HIL')
                return {
                    'success': True,
                    'message': 'Email movido exitosamente a HIL',
                    'message_id': message_id,
                    'action': 'moved_to_hil',
                    'email_info': {
                        'subject': message_info['subject'],
                        'from': message_info['sender']
                    },
                    'search_method': message_info['search_method'],
                    'original_location': message_info.get('found_in_folder', 'unknown'),
                    'move_details': move_result
                }
            else:
                print(f'Error moviendo email: {move_result["error"]}')
                return {
                    'success': False,
                    'error': f'Error moviendo email: {move_result["error"]}',
                    'message_id': message_id,
                    'search_method': message_info['search_method'],
                    'move_details': move_result
                }
                    
        except Exception as e:
            print(f'Error en mover_email_a_hil_mejorado: {str(e)}')
            import traceback
            print(f'Traceback: {traceback.format_exc()}')
            return {
                'success': False,
                'error': f'Excepción: {str(e)}',
                'message_id': message_id
            }