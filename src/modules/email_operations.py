# src/modules/email_operations.py -> 'Operaciones básicas de email'

import base64
import requests

class EmailOperations:
    def __init__(self, graph_client, email_search, folder_manager):
        """
        Inicializa EmailOperations con dependencias inyectadas.

        Args:
            graph_client: Instancia de GraphClient ya configurada
            email_search: Instancia de EmailSearch ya configurada
            folder_manager: Instancia de FolderManager ya configurada
        """
        self.graph_client = graph_client
        self.email_search = email_search
        self.folder_manager = folder_manager

    def get_full_email(self, message_id):
        """
        Obtiene todos los datos del email incluyendo attachments.
        """
        try:
            message_data = self.graph_client.make_graph_request(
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

            endpoint = f'/users/{self.graph_client.target_user_email}/messages/{message_id}/$value'
            url = f'https://graph.microsoft.com/v1.0{endpoint}'
            headers = self.graph_client._get_auth_headers()

            response = requests.get(url, headers=headers, timeout=30)
            print(f"Response status para .eml: {response.status_code}")

            if response.status_code == 200:
                eml_bytes = response.content
                print(f"EML obtenido: {len(eml_bytes)} bytes")
                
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
    
    def move_email_fast(self, message_id, target_folder_id):
        """
        Mover email RÁPIDO para flujo normal (notificaciones)
        
        Características:
        - Confía en status code 200 de Graph API
        - NO hace validación post-move exhaustiva
        - Retorna nuevo ID inmediatamente
        
        Tiempo estimado: 1-2 segundos
        
        Args:
            message_id: ID del mensaje a mover
            target_folder_id: ID de la carpeta destino
            
        Returns:
            dict: {
                'success': bool,
                'id_original': str,
                'id_nuevo': str,
                'folder_destino': str
            }
        """
        try:
            print(f'\n{"="*80}')
            print(f'MOVE RÁPIDO (flujo normal)')
            print(f'{"="*80}')
            print(f'Email: {message_id}')
            print(f'Destino: {target_folder_id}')
            
            move_data = {
                "destinationId": target_folder_id
            }

            # Hacer move sin validaciones adicionales
            result = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/messages/{message_id}/move', 
                method='POST', 
                data=move_data
            )

            if result is not None:
                nuevo_id = result.get('id', message_id)
                
                print(f'Email movido exitosamente:')
                print(f'ID original: {message_id}')
                print(f'ID nuevo: {nuevo_id}')
                print(f'Tiempo estimado: 1 segundo')
                
                return {
                    'success': True,
                    'id_original': message_id,
                    'id_nuevo': nuevo_id,
                    'folder_destino': target_folder_id,
                    'method': 'fast_move'
                }
            else:
                print(f'Error moviendo email {message_id}')
                return {
                    'success': False,
                    'id_original': message_id,
                    'error': 'Error en la petición de movimiento',
                    'method': 'fast_move'
                }
                
        except Exception as e:
            print(f'Error moviendo email rápido: {str(e)}')
            return {
                'success': False,
                'id_original': message_id,
                'error': str(e),
                'method': 'fast_move'
            }
    
    def move_email_with_search(self, message_id, target_folder_id):
        """
        Mover email CON BÚSQUEDA para flujo manual (/move-to-hil)
        
        Características:
        - Primero intenta búsqueda directa con retry
        - Si falla, hace búsqueda exhaustiva en carpetas
        - Valida que el move fue exitoso
        
        Tiempo estimado: 5-20 segundos
        
        Args:
            message_id: ID del mensaje a mover (puede ser ID viejo)
            target_folder_id: ID de la carpeta destino
            
        Returns:
            dict: Resultado detallado del move
        """
        try:
            print(f'\n{"="*80}')
            print(f'MOVE CON BÚSQUEDA (flujo manual)')
            print(f'{"="*80}')
            print(f'Email ID proporcionado: {message_id}')
            print(f'Destino: {target_folder_id}')
            
            # PASO 1: Intentar búsqueda directa con retry (eventual consistency)
            print('\nPASO 1: Búsqueda directa con retry...')
            message_data = self.email_search.get_message_with_retry(message_id, max_attempts=3)
            
            if message_data:
                print('Mensaje encontrado con búsqueda directa')
                # Usar el ID confirmado del mensaje
                confirmed_id = message_data.get('id', message_id)
                
                # Hacer move
                return self._execute_move_with_validation(confirmed_id, target_folder_id, 'direct_search')
            
            # PASO 2: Búsqueda exhaustiva en carpetas
            print('\nPASO 2: Búsqueda exhaustiva en carpetas...')
            search_result = self.email_search.search_message_by_paginated_id(message_id)
            
            if search_result['found']:
                message_data = search_result['data']
                confirmed_id = message_data.get('id', message_id)
                found_in_folder = search_result.get('found_in_folder', 'unknown')
                
                print(f'Mensaje encontrado en carpeta: "{found_in_folder}"')
                print(f'ID confirmado: {confirmed_id}')
                
                # Hacer move
                return self._execute_move_with_validation(
                    confirmed_id, 
                    target_folder_id, 
                    f'exhaustive_search_in_{found_in_folder}'
                )
            
            # PASO 3: No encontrado
            print('\nMensaje no encontrado después de búsqueda exhaustiva')
            return {
                'success': False,
                'error': 'Mensaje no encontrado después de búsqueda exhaustiva',
                'message_id': message_id,
                'search_methods_tried': ['direct_with_retry', 'folder_pagination'],
                'method': 'search_and_move'
            }
            
        except Exception as e:
            print(f'Error en move_with_search: {str(e)}')
            return {
                'success': False,
                'error': f'Excepción: {str(e)}',
                'message_id': message_id,
                'method': 'search_and_move'
            }
    
    def _execute_move_with_validation(self, message_id, target_folder_id, search_method):
        """
        Ejecuta el move y valida el resultado (para flujo manual)
        
        Args:
            message_id: ID confirmado del mensaje
            target_folder_id: ID de carpeta destino
            search_method: Método usado para encontrar el mensaje
        """
        try:
            print(f'\nEjecutando move...')
            
            move_data = {"destinationId": target_folder_id}
            
            url = f'https://graph.microsoft.com/v1.0/users/{self.graph_client.target_user_email}/messages/{message_id}/move'
            headers = self.graph_client._get_auth_headers()
            
            response = requests.post(url, headers=headers, json=move_data, timeout=30)
            
            print(f'Response status: {response.status_code}')
            
            if response.status_code in [200, 201]:
                result = response.json()
                nuevo_id = result.get('id', message_id)
                
                print(f'Move exitoso según Graph API')
                print(f'ID original: {message_id}')
                print(f'ID nuevo: {nuevo_id}')
                
                return {
                    'success': True,
                    'message': 'Email movido exitosamente',
                    'message_id': message_id,
                    'new_message_id': nuevo_id,
                    'target_folder_id': target_folder_id,
                    'search_method': search_method,
                    'response_status': response.status_code,
                    'method': 'search_and_move'
                }
            else:
                error_detail = f'HTTP {response.status_code}: {response.text}'
                print(f'Error en move: {error_detail}')
                
                return {
                    'success': False,
                    'error': error_detail,
                    'message_id': message_id,
                    'response_status': response.status_code,
                    'method': 'search_and_move'
                }
                    
        except requests.exceptions.Timeout:
            return {
                'success': False,
                'error': 'Timeout ejecutando move',
                'message_id': message_id,
                'method': 'search_and_move'
            }
        except requests.exceptions.RequestException as e:
            return {
                'success': False,
                'error': f'Error de conexión: {str(e)}',
                'message_id': message_id,
                'method': 'search_and_move'
            }
        except Exception as e:
            return {
                'success': False,
                'error': f'Error inesperado: {str(e)}',
                'message_id': message_id,
                'method': 'search_and_move'
            }
    
    def move_email_to_folder(self, message_id, folder_id):
        """
        Redirige a move_email_fast (flujo normal por defecto)
        
        Mantenido por compatibilidad con código existente.
        Se recomienda usar move_email_fast() o move_email_with_search() directamente.
        """
        return self.move_email_fast(message_id, folder_id)
    
    def move_email_to_improved_hil(self, message_id):
        """
        Versión mejorada de mover a HIL (flujo manual /move-to-hil)
        
        Usa move_email_with_search() para manejar IDs viejos o desactualizados
        """
        try:
            print(f'\n{"="*80}')
            print(f'MOVIMIENTO A HIL OPTIMIZADO')
            print(f'{"="*80}')
            print(f'Message ID: {message_id}')
            
            # 1. Forzar obtención del token si no existe
            if not self.graph_client._access_token:
                print('Token no presente, obteniendo token...')
                try:
                    self.graph_client._get_access_token()
                    print(f'Token obtenido: {bool(self.graph_client._access_token)}')
                except Exception as e:
                    return {
                        'success': False,
                        'error': f'Error obteniendo token: {str(e)}',
                        'message_id': message_id,
                        'details': 'Verificar CLIENT_ID, CLIENT_SECRET, TENANT_ID'
                    }
            
            # 2. Obtener/crear carpeta HIL
            hil_folder_id = self.folder_manager.get_or_create_hil_folder()
            if not hil_folder_id:
                return {
                    'success': False,
                    'error': 'No se pudo obtener/crear carpeta HIL',
                    'message_id': message_id
                }
            
            print(f'Carpeta HIL ID: {hil_folder_id}')
            
            # 3. Usar move_with_search (maneja IDs viejos y búsqueda exhaustiva)
            result = self.move_email_with_search(message_id, hil_folder_id)
            
            if result['success']:
                print(f'Email movido exitosamente a HIL')
                
                # Obtener información adicional del mensaje si está disponible
                email_info = {}
                if 'message_data' in result:
                    message_data = result['message_data']
                    email_info = {
                        'subject': message_data.get('subject', 'Unknown'),
                        'from': 'Unknown'
                    }
                    if message_data.get('from') and message_data['from'].get('emailAddress'):
                        email_info['from'] = message_data['from']['emailAddress'].get('address', 'Unknown')
                
                return {
                    'success': True,
                    'message': 'Email movido exitosamente a HIL',
                    'message_id': message_id,
                    'new_message_id': result.get('new_message_id'),
                    'action': 'moved_to_hil',
                    'email_info': email_info,
                    'search_method': result.get('search_method', 'unknown'),
                    'move_details': result
                }
            else:
                print(f'Error moviendo email: {result["error"]}')
                return {
                    'success': False,
                    'error': f'Error moviendo email: {result["error"]}',
                    'message_id': message_id,
                    'move_details': result
                }
                    
        except Exception as e:
            print(f'Error en move_email_to_improved_hil: {str(e)}')
            import traceback
            print(f'Traceback: {traceback.format_exc()}')
            return {
                'success': False,
                'error': f'Excepción: {str(e)}',
                'message_id': message_id
            }