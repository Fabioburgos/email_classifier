# src/modules/email_search.py -> 'Búsqueda avanzada de emails'

import time
import requests

class EmailSearch:
    def __init__(self, graph_client, folder_manager):
        """
        Inicializa EmailSearch con dependencias inyectadas.

        Args:
            graph_client: Instancia de GraphClient ya configurada
            folder_manager: Instancia de FolderManager ya configurada
        """
        self.graph_client = graph_client
        self.folder_manager = folder_manager

    def get_message_with_retry(self, message_id, max_attempts=3):
        """
        Obtiene un mensaje con retry para manejar eventual consistency
        
        Args:
            message_id: ID del mensaje a buscar
            max_attempts: Número máximo de intentos (default: 3)
            
        Returns:
            dict: Datos del mensaje o None si no se encuentra
        """
        for attempt in range(max_attempts):
            try:
                print(f'Intento {attempt + 1}/{max_attempts} de búsqueda directa: {message_id}')
                
                message_data = self.graph_client.make_graph_request(
                    f'/users/{self.graph_client.target_user_email}/messages/{message_id}'
                )
                
                if message_data:
                    print(f'Mensaje encontrado en intento {attempt + 1}')
                    return message_data
                    
            except Exception as e:
                print(f'Intento {attempt + 1} falló: {str(e)}')
            
            # Si no es el último intento, esperar para eventual consistency
            if attempt < max_attempts - 1:
                wait_time = 1 + (attempt * 0.5)  # 1s, 1.5s, 2s
                print(f'Esperando {wait_time}s antes del siguiente intento...')
                time.sleep(wait_time)
        
        print(f'Mensaje no encontrado después de {max_attempts} intentos')
        return None

    def search_message_in_folder_paginated(self, message_id, folder_id, folder_name, max_pages = 2):
        """
        Busca un mensaje en una carpeta con LÍMITE ESTRICTO de páginas
        
        Args:
            message_id: ID del mensaje a buscar
            folder_id: ID de la carpeta donde buscar
            folder_name: Nombre de la carpeta (para logging)
            max_pages: Máximo de páginas a revisar (default: 2 = 200 emails)
        """
        try:
            print(f'Buscando mensaje {message_id} en carpeta "{folder_name}" (máx {max_pages} páginas)...')            
            
            url = f'/users/{self.graph_client.target_user_email}/mailFolders/{folder_id}/messages'
            mensajes_revisados = 0
            pages_checked = 0
            
            while url and pages_checked < max_pages:
                pages_checked += 1
                print(f'Página {pages_checked}/{max_pages} en "{folder_name}" (revisados: {mensajes_revisados})')
                
                if url.startswith('http'):
                    headers = self.graph_client._get_auth_headers()
                    response = requests.get(url, headers = headers, timeout = 15)
                    if response.status_code == 200:
                        messages_data = response.json()
                    else:
                        print(f'Error en paginación: {response.status_code}')
                        break
                else:
                    messages_data = self.graph_client.make_graph_request(url)
                
                if not messages_data or 'value' not in messages_data:
                    print('No hay más mensajes en esta carpeta')
                    break
                
                mensajes_en_pagina = messages_data['value']
                mensajes_revisados += len(mensajes_en_pagina)
                
                # Buscar el mensaje en esta página
                for mensaje in mensajes_en_pagina:
                    if mensaje.get('id') == message_id:
                        print(f'¡MENSAJE ENCONTRADO en carpeta "{folder_name}"!')
                        return {
                            'found': True,
                            'data': mensaje,
                            'method': 'folder_pagination',
                            'found_in_folder': folder_name,
                            'found_at_folder_id': folder_id,
                            'pages_searched': pages_checked,
                            'messages_checked': mensajes_revisados
                        }
                
                # Verificar si hay siguiente página
                url = messages_data.get('@odata.nextLink', None)
                
                if pages_checked >= max_pages and url:
                    print(f'Límite de páginas alcanzado ({max_pages}), deteniendo búsqueda en "{folder_name}"')
                    break
            
            print(f'Mensaje no encontrado en "{folder_name}" (páginas: {pages_checked}, mensajes: {mensajes_revisados})')
            return {
                'found': False,
                'searched_in_folder': folder_name,
                'messages_checked': mensajes_revisados,
                'pages_checked': pages_checked
            }
            
        except Exception as e:
            print(f'Error buscando en carpeta "{folder_name}": {str(e)}')
            return {
                'found': False,
                'error': f'Error en carpeta {folder_name}: {str(e)}'
            }

    def search_message_by_paginated_id(self, message_id):
        """
        Busca un mensaje por su ID de manera paginada.
        Búsqueda con priorización y límites estrictos
        
        Estrategia:
        1. Búsqueda directa con retry (manejar eventual consistency)
        2. Búsqueda en carpetas de ALTA prioridad (límite 2 páginas)
        3. Búsqueda en carpetas de BAJA prioridad (límite 2 páginas)
        """
        try:
            print(f'\n{"="*80}')
            print(f'BÚSQUEDA OPTIMIZADA DE MENSAJE: {message_id}')
            print(f'{"="*80}')
            
            # MÉTODO 1: Búsqueda directa con retry (2-3 segundos)
            print('\nMÉTODO 1: Búsqueda directa con retry...')
            message_data = self.get_message_with_retry(message_id, max_attempts = 3)
            if message_data:
                print('Mensaje encontrado con búsqueda directa')
                return {
                    'found': True,
                    'data': message_data,
                    'method': 'direct_with_retry',
                    'time_estimate': '2-3 segundos'
                }
            
            print('Búsqueda directa falló, continuando con búsqueda por carpetas...')
            
            # MÉTODO 2: Búsqueda en carpetas PRIORIZADAS (5-15 segundos)
            print('\nMÉTODO 2: Búsqueda en carpetas priorizadas...')
            carpetas_a_buscar = self.folder_manager.get_folders_for_search()
            
            # Separar por prioridad
            high_priority = [c for c in carpetas_a_buscar if c['priority'] == 'high']
            medium_priority = [c for c in carpetas_a_buscar if c['priority'] == 'medium']
            low_priority = [c for c in carpetas_a_buscar if c['priority'] == 'low']
            
            print(f'Carpetas HIGH: {len(high_priority)}, MEDIUM: {len(medium_priority)}, LOW: {len(low_priority)}')
            
            # Buscar en carpetas HIGH (2 páginas cada una)
            for carpeta_info in high_priority:
                folder_id = carpeta_info['id']
                folder_name = carpeta_info['name']
                
                print(f'\nBuscando en carpeta HIGH PRIORITY: "{folder_name}"')
                result = self.search_message_in_folder_paginated(
                    message_id, 
                    folder_id, 
                    folder_name, 
                    max_pages = 2  # 200 emails máximo
                )
                if result['found']:
                    print(f'Mensaje encontrado en carpeta de alta prioridad: "{folder_name}"')
                    return result
            
            # Buscar en carpetas MEDIUM (2 páginas cada una)
            for carpeta_info in medium_priority:
                folder_id = carpeta_info['id']
                folder_name = carpeta_info['name']
                
                print(f'\nBuscando en carpeta MEDIUM PRIORITY: "{folder_name}"')
                result = self.search_message_in_folder_paginated(
                    message_id, 
                    folder_id, 
                    folder_name, 
                    max_pages = 2  # 200 emails máximo
                )
                if result['found']:
                    print(f'Mensaje encontrado en carpeta de prioridad media: "{folder_name}"')
                    return result
            
            # Buscar en carpetas LOW (1 páginas cada una)
            for carpeta_info in low_priority:
                folder_id = carpeta_info['id']
                folder_name = carpeta_info['name']
                
                print(f'\nBuscando en carpeta LOW PRIORITY: "{folder_name}"')
                result = self.search_message_in_folder_paginated(
                    message_id, 
                    folder_id, 
                    folder_name, 
                    max_pages = 1  # 100 emails máximo
                )
                if result['found']:
                    print(f'Mensaje encontrado en carpeta de baja prioridad: "{folder_name}"')
                    return result
            
            # MÉTODO 3: Búsqueda global con filtro (último recurso)
            print('\nMÉTODO 3: Búsqueda global con filtro...')
            result = self.search_global_message_with_filter(message_id)
            if result['found']:
                return result
            
            print(f'\n{"="*80}')
            print(f'MENSAJE NO ENCONTRADO: {message_id}')
            print(f'{"="*80}')
            return {
                'found': False,
                'error': 'Mensaje no encontrado después de búsqueda exhaustiva optimizada',
                'methods_tried': ['direct_with_retry', 'folder_search_prioritized', 'global_filter'],
                'folders_searched': len(carpetas_a_buscar)
            }
            
        except Exception as e:
            print(f'Error en búsqueda paginada: {str(e)}')
            return {
                'found': False,
                'error': f'Excepción en búsqueda: {str(e)}'
            }
    
    def search_global_message_with_filter(self, message_id):
        """
        Realiza una búsqueda global con filtro para encontrar el mensaje.
        """
        try:
            print(f'Búsqueda global con filtro para: {message_id}')
            
            # Método 1: Filtro por ID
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
        Valida si un mensaje existe usando búsqueda optimizada
        """
        try:
            print(f'\n{"="*80}')
            print(f'VALIDACIÓN MEJORADA DE MENSAJE: {message_id}')
            print(f'{"="*80}')
            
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
            
            # Mejorar detección de carpeta
            actual_folder_name = self.folder_manager.get_folder_name_by_id(parent_folder_id)
            
            # Si obtuvimos el nombre real, usarlo; si no, usar el del search_result
            if actual_folder_name and actual_folder_name.upper() != 'UNKNOWN':
                found_in_folder = actual_folder_name
            elif found_in_folder == 'unknown' or not found_in_folder:
                found_in_folder = 'UNKNOWN'
            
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
    
    def should_process_email(self, message_id):
        """
        Validación combinada anti-bucle (optimizada)
        
        Combina email_comes_from_inbox() y email_already_processed()
        en UNA SOLA función para reducir requests.
        
        Returns:
            tuple: (should_process: bool, folder_name: str, reason: str)
        """
        try:
            print(f'\n{"="*80}')
            print(f'VALIDACIÓN ANTI-BUCLE: {message_id}')
            print(f'{"="*80}')
            
            # Obtener información básica del email (1 request)
            message_data = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/messages/{message_id}'
            )

            if not message_data:
                print(f'No se pudo obtener información del email: {message_id}')
                return (False, 'UNKNOWN', 'email_not_found')
            
            # Obtener el ID de la carpeta padre
            parent_folder_id = message_data.get('parentFolderId', '')
            
            if not parent_folder_id:
                print('Email sin parentFolderId - asumir inbox')
                return (True, 'inbox', 'no_parent_folder')
            
            # Obtener nombre de la carpeta padre (1 request)
            folder_data = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/mailFolders/{parent_folder_id}'
            )

            if not folder_data:
                print('No se pudo obtener info de la carpeta padre')
                return (False, 'UNKNOWN', 'folder_not_found')
            
            folder_name = folder_data.get('displayName', '').lower().strip()
            print(f'Email está en carpeta: "{folder_name}"')
            
            # VALIDACIÓN 1: ¿Está en Inbox?
            inbox_names = ['inbox', 'bandeja de entrada', 'recibidos']
            is_in_inbox = any(inbox_name in folder_name for inbox_name in inbox_names)
            
            if not is_in_inbox:
                print(f'NO PROCESAR - Email NO está en Inbox')
                print(f'Carpeta actual: "{folder_name}"')
                return (False, folder_name, 'not_in_inbox')
            
            # VALIDACIÓN 2: ¿Ya fue procesado? (está en carpeta objetivo)
            carpetas_objetivo = ['alta/baja', 'no clasificables', 'no autorizados']
            
            for carpeta in carpetas_objetivo:
                if carpeta.lower() in folder_name:
                    print(f'NO PROCESAR - Email ya procesado')
                    print(f'Carpeta objetivo detectada: "{carpeta}"')
                    return (False, folder_name, 'already_processed')
            
            # PROCESAR: Está en Inbox y no fue procesado
            print(f'PROCESAR - Email en Inbox y no procesado')
            return (True, folder_name, 'should_process')
            
        except Exception as e:
            print(f'Error en validación anti-bucle: {str(e)}')
            return (False, 'ERROR', f'exception: {str(e)}')
    
    def email_comes_from_inbox(self, message_id):
        """
        DEPRECATED: Usar should_process_email() en su lugar
        Mantenido por compatibilidad temporal
        """
        should_process, folder_name, reason = self.should_process_email(message_id)
        return folder_name.lower() in ['inbox', 'bandeja de entrada', 'recibidos']
    
    def email_already_processed(self, message_id):
        """
        DEPRECATED: Usar should_process_email() en su lugar
        Mantenido por compatibilidad temporal
        """
        should_process, folder_name, reason = self.should_process_email(message_id)
        carpetas_objetivo = ['alta/baja', 'no clasificables', 'no autorizados']
        return any(carpeta.lower() in folder_name.lower() for carpeta in carpetas_objetivo)