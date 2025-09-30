# src/modules/email_search.py -> 'Búsqueda avanzada de emails'

import requests
from .graph_client import GraphClient
from .folder_manager import FolderManager

class EmailSearch:
    def __init__(self):
        self.graph_client = GraphClient()
        self.folder_manager = FolderManager()

    def search_message_by_paginated_id(self, message_id):
        """
        Busca un mensaje por su ID de manera paginada.
        """
        try:
            print(f'=== BÚSQUEDA PAGINADA DE MENSAJE: {message_id} ===')
            
            # Método 1: Búsqueda directa (puede fallar si está "escondido")
            print('Método 1: Búsqueda directa...')
            message_data = self.graph_client.make_graph_request(f'/users/{self.graph_client.target_user_email}/messages/{message_id}')
            if message_data:
                print('Mensaje encontrado con búsqueda directa')
                return {
                    'found': True,
                    'data': message_data,
                    'method': 'direct_search'
                }
            
            print('Búsqueda directa falló, intentando métodos alternativos...')
            
            # Método 2: Búsqueda en carpetas específicas (incluyendo "no clasificables")
            print('Método 2: Búsqueda en carpetas específicas...')
            
            # Obtener carpetas objetivo donde podría estar el mensaje
            carpetas_a_buscar = self.folder_manager.get_folders_for_search()

            for carpeta_info in carpetas_a_buscar:
                folder_id = carpeta_info['id']
                folder_name = carpeta_info['name']
                
                print(f'Buscando en carpeta: "{folder_name}" (ID: {folder_id})')
                
                result = self.search_message_in_folder_paginated(message_id, folder_id, folder_name)
                if result['found']:
                    print(f'Mensaje encontrado en carpeta: "{folder_name}"')
                    return result
            
            # Método 3: Búsqueda global con filtro (último recurso)
            print('Método 3: Búsqueda global con filtro...')
            result = self.search_global_message_with_filter(message_id)
            if result['found']:
                return result
            
            print(f'Mensaje {message_id} no encontrado con ningún método')
            return {
                'found': False,
                'error': 'Mensaje no encontrado con búsqueda exhaustiva',
                'methods_tried': ['direct_search', 'folder_search', 'global_filter']
            }
            
        except Exception as e:
            print(f'Error en búsqueda paginada: {str(e)}')
            return {
                'found': False,
                'error': f'Excepción en búsqueda: {str(e)}'
            }
    
    def search_message_in_folder_paginated(self, message_id, folder_id, folder_name):
        """
        Busca un mensaje en una carpeta específica de manera paginada.
        """
        try:
            print(f'Buscando mensaje {message_id} en carpeta "{folder_name}"...')
            
            url = f'/users/{self.graph_client.target_user_email}/mailFolders/{folder_id}/messages'
            mensajes_revisados = 0
            max_mensajes = 1000  # Límite de seguridad
            
            while url and mensajes_revisados < max_mensajes:
                print(f'Consultando página: {url} (revisados: {mensajes_revisados})')
                
                if url.startswith('http'):
                    headers = self.graph_client._get_auth_headers()
                    response = requests.get(url, headers = headers, timeout = 15)
                    if response.status_code == 200:
                        messages_data = response.json()
                    else:
                        print(f'Error en paginación: {response.status_code}')
                        break
                else:
                    # Endpoint relativo
                    messages_data = self.graph_client.make_graph_request(url)
                
                if not messages_data or 'value' not in messages_data:
                    print('No hay más mensajes en esta carpeta')
                    break
                
                mensajes_en_pagina = messages_data['value']
                mensajes_revisados += len(mensajes_en_pagina)
                
                print(f'Revisando {len(mensajes_en_pagina)} mensajes en esta página...')
                
                # Buscar el mensaje en esta página
                for mensaje in mensajes_en_pagina:
                    if mensaje.get('id') == message_id:
                        print(f'¡MENSAJE ENCONTRADO en carpeta "{folder_name}"!')
                        return {
                            'found': True,
                            'data': mensaje,
                            'method': 'folder_pagination',
                            'found_in_folder': folder_name,
                            'found_at_folder_id': folder_id
                        }
                
                # Verificar si hay siguiente página
                url = messages_data.get('@odata.nextLink', None)
                if url:
                    print('Hay más páginas en esta carpeta...')
            
            print(f'Mensaje no encontrado en carpeta "{folder_name}" (revisados: {mensajes_revisados} mensajes)')
            return {
                'found': False,
                'searched_in_folder': folder_name,
                'messages_checked': mensajes_revisados
            }
            
        except Exception as e:
            print(f'Error buscando en carpeta "{folder_name}": {str(e)}')
            return {
                'found': False,
                'error': f'Error en carpeta {folder_name}: {str(e)}'
            }
    
    def search_global_message_with_filter(self, message_id):
        """
        Realiza una búsqueda global con filtro para encontrar el mensaje.
        """
        try:
            print(f'Búsqueda global con filtro para: {message_id}')
            
            # Método 1: Filtro por ID (si Graph lo soporta)
            try:
                filter_query = f"?$filter=id eq '{message_id}'"
                endpoint = f'/users/{self.graph_client.target_user_email}/messages{filter_query}'
                result = self.graph_client.make_graph_request(endpoint)

                if result and 'value' in result and len(result['value']) > 0:
                    message_data = result['value'][0]
                    print('Mensaje encontrado con filtro global por ID')
                    return {
                        'found': True,
                        'data': message_data,
                        'method': 'global_filter_id'
                    }
            except Exception as e:
                print(f'Filtro global por ID falló: {str(e)}')
            
            # Método 2: Búsqueda por conversationId si está disponible
            try:
                pass
            except:
                pass
            
            print('Búsqueda global con filtro no encontró el mensaje')
            return {
                'found': False,
                'method_tried': 'global_filter'
            }
            
        except Exception as e:
            print(f'Error en búsqueda global: {str(e)}')
            return {
                'found': False,
                'error': f'Error en búsqueda global: {str(e)}'
            }
    
    def validate_message_exists_enhanced(self, message_id):
        """
        Valida si un mensaje existe en la carpeta HIL
        """
        try:
            print(f'=== VALIDACIÓN MEJORADA DE MENSAJE: {message_id} ===')
            
            # Usar la nueva búsqueda paginada
            search_result = self.search_message_by_paginated_id(message_id)
            
            if not search_result['found']:
                print(f'Mensaje {message_id} no encontrado con búsqueda mejorada')
                return None
            
            message_data = search_result['data']
            method = search_result.get('method', 'unknown')
            found_in_folder = search_result.get('found_in_folder', 'unknown')
            
            # Extraer información relevante
            subject = message_data.get('subject', 'Sin asunto')
            sender = 'Desconocido'
            if message_data.get('from') and message_data['from'].get('emailAddress'):
                sender = message_data['from']['emailAddress'].get('address', 'Desconocido')
            
            parent_folder_id = message_data.get('parentFolderId', '')
            
            # MEJORAR DETECCIÓN DE CARPETA HIL
            actual_folder_name = self.folder_manager.get_folder_name_by_id(parent_folder_id)
            
            # Si obtuvimos el nombre real, usarlo; si no, usar el del search_result
            if actual_folder_name and actual_folder_name.upper() != 'UNKNOWN':
                found_in_folder = actual_folder_name
            elif found_in_folder == 'unknown' or not found_in_folder:
                found_in_folder = 'UNKNOWN'
            
            print(f'Mensaje encontrado con método: {method}')
            print(f'   Asunto: {subject}')
            print(f'   De: {sender}')
            print(f'   Carpeta actual ID: {parent_folder_id}')
            print(f'   Carpeta actual nombre: {found_in_folder}')
            
            return {
                'data': message_data,
                'subject': subject,
                'sender': sender,
                'current_folder_id': parent_folder_id,
                'search_method': method,
                'found_in_folder': found_in_folder
            }
            
        except Exception as e:
            print(f'Error en validación mejorada: {str(e)}')
            return None
    
    def email_comes_from_inbox(self, message_id):
        """
        Verifica si un email proviene de la bandeja de entrada.
        """
        try:
            message_data = self.graph_client.make_graph_request(f'/users/{self.graph_client.target_user_email}/messages/{message_id}')
            if not message_data:
                return False
                
            parent_folder_id = message_data.get('parentFolderId', '')
            
            # Obtener info de la carpeta padre
            folder_data = self.graph_client.make_graph_request(f'/users/{self.graph_client.target_user_email}/mailFolders/{parent_folder_id}')
            if not folder_data:
                return False
                
            folder_name = folder_data.get('displayName', '').lower().strip()
            
            # Verificar que sea inbox (varios nombres posibles)
            inbox_names = ['inbox', 'bandeja de entrada', 'recibidos']
            return any(inbox_name in folder_name for inbox_name in inbox_names)
            
        except Exception as e:
            print(f'Error verificando inbox: {str(e)}')
            return False
    
    def email_already_processed(self, message_id):
        """
        Verifica si un email ya ha sido procesado.
        """
        try:
            print(f'Verificando ubicación del email: {message_id}')
            
            # Obtener información básica del email (1 sola llamada API)
            message_data = self.graph_client.make_graph_request(f'/users/{self.graph_client.target_user_email}/messages/{message_id}')

            if not message_data:
                print(f'No se pudo obtener información del email: {message_id}')
                return False  # Si no podemos verificar, mejor procesar
            
            # Obtener el ID de la carpeta padre
            parent_folder_id = message_data.get('parentFolderId', '')
            
            if not parent_folder_id:
                print('Email sin parentFolderId - probablemente inbox')
                return False  # Sin carpeta padre, procesar
            
            # Obtener nombre de la carpeta padre (1 sola llamada API más)
            folder_data = self.graph_client.make_graph_request(f'/users/{self.graph_client.target_user_email}/mailFolders/{parent_folder_id}')

            if not folder_data:
                print('No se pudo obtener info de la carpeta padre')
                return False  # Si no sabemos la carpeta, procesar
            
            folder_name = folder_data.get('displayName', '').lower().strip()
            print(f'Email está en carpeta: "{folder_name}"')
            
            # Verificación simple: ¿está en una de nuestras carpetas objetivo?
            carpetas_objetivo = ['alta/baja', 'no clasificables', 'no autorizados']
            
            for carpeta in carpetas_objetivo:
                if carpeta.lower() in folder_name:
                    print(f'EMAIL YA PROCESADO - Está en: "{folder_name}"')
                    print(f'Email ID: {message_id}')
                    print(f'Carpeta objetivo detectada: "{carpeta}"')
                    return True
            
            # Si llegamos aquí, está en otra carpeta (probablemente inbox)
            print(f'Email en carpeta no procesada: "{folder_name}"')
            print(f'Necesita procesamiento')
            return False
            
        except Exception as e:
            print(f'Error verificando ubicación del email: {str(e)}')
            return False