# src/modules/folder_manager.py -> 'Gestión de carpetas'

import time
import requests

class FolderManager:
    # CACHÉ DE CLASE - Persiste durante toda la ejecución Lambda
    _folders_cache = None
    _cache_timestamp = None
    _cache_ttl = 300  # 5 minutos

    def __init__(self, graph_client):
        """
        Inicializa FolderManager con dependencias inyectadas.

        Args:
            graph_client: Instancia de GraphClient ya configurada
        """
        self.graph_client = graph_client

    def clear_cache(self):
        """Limpia el caché manualmente si es necesario"""
        FolderManager._folders_cache = None
        FolderManager._cache_timestamp = None
        print('Caché de carpetas limpiado')
    
    def create_folder(self, nombre_carpeta):
        """
        Crea una nueva carpeta en el buzón de correo.
        """
        try:
            print(f'Creando carpeta: {nombre_carpeta}')

            folder_data = folder_data = {
                "displayName": nombre_carpeta
            }

            result = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/mailFolders',
                method = 'POST', 
                data = folder_data
            )

            if result and 'id' in result:
                print(f'Carpeta "{nombre_carpeta}" creada exitosamente con ID: {result["id"]}')
                self.clear_cache() # Invalidar caché al crear carpeta
                return result['id']
            else:
                print(f'Error creando carpeta "{nombre_carpeta}"')
                return None
                
        except Exception as e:
            print(f'Error creando carpeta "{nombre_carpeta}": {str(e)}')
            return None
    
    def get_all_folders(self, force_refresh = False):
        """
        Obtiene TODAS las carpetas usando paginación y CACHÉ

        Args:
            force_refresh: Forzar actualización del caché
        """
        try:
            # verificar caché
            now = time.time()
            if (not force_refresh and 
                FolderManager._folders_cache is not None and 
                FolderManager._cache_timestamp is not None and 
                (now - FolderManager._cache_timestamp) < FolderManager._cache_ttl):
                print(f'Usando caché de carpetas ({len(FolderManager._folders_cache)} carpetas)')
                return FolderManager._folders_cache
            
            print('Obteniendo carpetas desde Graph API (caché expirado o vacío)...')

            todas_las_carpetas = []
            url = f'/users/{self.graph_client.target_user_email}/mailFolders'
            pages_fetched = 0
            max_pages = 2  # Límite de seguridad

            while url and pages_fetched < max_pages:
                print(f'Consultando página {pages_fetched + 1}: {url[:100]}...')
                
                if url.startswith('http'):
                    headers = self.graph_client._get_auth_headers()
                    response = requests.get(url, headers = headers, timeout = 10)

                    if response.status_code == 200:
                        folders_data = response.json()
                    else:
                        print(f'Error en paginación: {response.status_code}')
                        break
                else:
                    # Es un endpoint relativo
                    folders_data = self.graph_client.make_graph_request(url)
                
                if not folders_data or 'value' not in folders_data:
                    break
                    
                carpetas_en_esta_pagina = folders_data['value']
                todas_las_carpetas.extend(carpetas_en_esta_pagina)
                pages_fetched += 1
                
                print(f'Carpetas obtenidas en esta página: {pages_fetched}: {len(carpetas_en_esta_pagina)}')
                
                # Verificar si hay siguiente página
                url = folders_data.get('@odata.nextLink', None)
            
            print(f'Total de carpetas obtenidas: {len(todas_las_carpetas)} (en {pages_fetched} páginas)')
            
            # Guardar en caché
            FolderManager._folders_cache = todas_las_carpetas
            FolderManager._cache_timestamp = now

            return todas_las_carpetas
            
        except Exception as e:
            print(f'Error obteniendo todas las carpetas: {str(e)}')

            # Si hay error, retornar caché viejo si existe
            if FolderManager._folders_cache:
                print('Usando caché viejo por error en API')
                return FolderManager._folders_cache
            return []
    
    def find_folder_by_name(self, nombre_carpeta):
        """
        Busca una carpeta específica por nombre usando filtros de Graph API.
        """
        try:
            print(f'Búsqueda específica para: "{nombre_carpeta}"')
            
            # Intentar con filtro exact match
            filter_query = f"?$filter=displayName eq '{nombre_carpeta}'"
            endpoint = f'/users/{self.graph_client.target_user_email}/mailFolders{filter_query}'

            result = self.graph_client.make_graph_request(endpoint)
            
            if result and 'value' in result and len(result['value']) > 0:
                folder_id = result['value'][0]['id']
                print(f'Carpeta encontrada con filtro: {folder_id}')
                return folder_id
            else:
                print(f'No encontrada con filtro exacto')
                return None
                
        except Exception as e:
            print(f'Error en búsqueda específica: {str(e)}')
            return None
    
    def create_folder_with_conflict_handling(self, nombre_carpeta):
        """
        Crea carpeta con manejo específico.
        """
        try:
            print(f'Creando carpeta: {nombre_carpeta}')
            
            folder_data = {
                "displayName": nombre_carpeta
            }
            
            result = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/mailFolders', 
                method = 'POST', 
                data = folder_data
            )
            
            if result and 'id' in result:
                print(f'Carpeta "{nombre_carpeta}" creada exitosamente con ID: {result["id"]}')
                self.clear_cache() 
                return result['id']
            else:
                print(f'Error creando carpeta "{nombre_carpeta}"')
                print(f'Intentando búsqueda post-error para "{nombre_carpeta}"')
                folder_id = self.find_folder_by_name(nombre_carpeta)
                
                if folder_id:
                    print(f'Carpeta encontrada después del error de creación')
                    return folder_id
                
                return None
                
        except Exception as e:
            print(f'Error creando carpeta "{nombre_carpeta}": {str(e)}')
            return None
    
    def get_or_create_target_folders(self):
        """
        Obtiene los IDs de las carpetas objetivo y las crea si no existen.
        """
        print('Obteniendo/creando carpetas objetivo...')

        # Carpetas requeridas
        carpetas_requeridas = ['alta/baja', 'no clasificables', 'no autorizados']

        # Obtener todas las carpetas con caché
        todas_las_carpetas = self.get_all_folders()
        
        if not todas_las_carpetas:
            print('Error obteniendo carpetas existentes')
            return {}
        
        # Mapear carpetas existentes
        carpetas_existentes = {}
        nombres_originales = {}
        
        for folder in todas_las_carpetas:
            folder_name_original = folder.get('displayName', '')
            folder_name_lower = folder_name_original.lower().strip()
            folder_id = folder.get('id', '')
            
            carpetas_existentes[folder_name_lower] = folder_id
            nombres_originales[folder_name_lower] = folder_name_original
        
        print(f'Total de carpetas encontradas: {len(todas_las_carpetas)}')
        
        # Verificar y crear carpetas faltantes
        folders = {}
        for carpeta_requerida in carpetas_requeridas:
            carpeta_lower = carpeta_requerida.lower().strip()
            
            print(f'Procesando carpeta requerida: "{carpeta_requerida}"')
            
            if carpeta_lower in carpetas_existentes:
                folders[carpeta_lower] = carpetas_existentes[carpeta_lower]
                nombre_original = nombres_originales[carpeta_lower]
                print(f'Carpeta "{carpeta_requerida}" ya existe como "{nombre_original}"')
            else:
                print(f'Carpeta "{carpeta_requerida}" no encontrada en la lista, intentando crear...')
                
                # Búsqueda específica por si existe con nombre diferente
                folder_id_existente = self.find_folder_by_name(carpeta_requerida)
                
                if folder_id_existente:
                    print(f'Carpeta "{carpeta_requerida}" encontrada con búsqueda específica')
                    folders[carpeta_lower] = folder_id_existente
                else:
                    # Realmente no existe, crear
                    folder_id = self.create_folder_with_conflict_handling(carpeta_requerida)
                    
                    if folder_id:
                        folders[carpeta_lower] = folder_id
                        print(f'Carpeta "{carpeta_requerida}" creada exitosamente')
                    else:
                        print(f'Error creando carpeta "{carpeta_requerida}"')
        
        print(f'Carpetas finales disponibles: {list(folders.keys())}')
        return folders

    def get_or_create_hil_folder(self):
        """
        Obtiene o crea la carpeta "HIL" en el buzón.
        """
        print('=== INICIANDO OBTENCIÓN/CREACIÓN DE CARPETA HIL ===')
        
        try:
            # Obtener todas las carpetas con caché
            todas_las_carpetas = self.get_all_folders()
            
            if not todas_las_carpetas:
                print('ERROR: No se pudieron obtener las carpetas existentes')
                return None
            
            print(f'Total de carpetas obtenidas: {len(todas_las_carpetas)}')
            
            # Buscar carpeta HIL con búsqueda más flexible
            hil_folder_id = None
            for folder in todas_las_carpetas:
                folder_name_original = folder.get('displayName', '')
                folder_name_lower = folder_name_original.lower().strip()
                folder_id = folder.get('id', '')
                                
                # Búsqueda más flexible para HIL
                if (folder_name_lower == 'hil' or 
                    folder_name_lower == 'hil ' or 
                    folder_name_lower == ' hil' or
                    folder_name_lower.replace(' ', '') == 'hil'):
                    
                    print(f'CARPETA HIL ENCONTRADA: "{folder_name_original}" ID: {folder_id}')
                    hil_folder_id = folder_id
                    break
            
            if hil_folder_id:
                print(f'Validando carpeta HIL con ID: {hil_folder_id}')
                folder_info = self.graph_client.make_graph_request(
                    f'/users/{self.graph_client.target_user_email}/mailFolders/{hil_folder_id}'
                )
                if folder_info:
                    print(f'Carpeta HIL validada: "{folder_info.get("displayName", "")}"')
                    return hil_folder_id
                else:
                    print('El ID de carpeta HIL no es válido, necesita crear nueva')
                    hil_folder_id = None
            
            if not hil_folder_id:
                print('Carpeta HIL no encontrada, creando nueva...')
                hil_folder_id = self.create_hil_folder_with_validation()
                
                if hil_folder_id:
                    print(f'Carpeta HIL creada exitosamente: {hil_folder_id}')
                    return hil_folder_id
                else:
                    print('Error creando carpeta HIL')
                    return None
            
            return hil_folder_id
            
        except Exception as e:
            print(f'ERROR en obtener_o_crear_carpeta_hil: {str(e)}')
            import traceback
            print(f'Traceback: {traceback.format_exc()}')
            return None
    
    def create_hil_folder_with_validation(self):
        """
        Crea la carpeta HIL con validación completa
        """
        try:
            print('Creando carpeta HIL...')
            
            folder_data = {
                "displayName": "HIL"
            }
            
            # Intentar crear la carpeta
            headers = self.graph_client._get_auth_headers()
            
            url = f'https://graph.microsoft.com/v1.0/users/{self.graph_client.target_user_email}/mailFolders'
            
            response = requests.post(url, headers = headers, json = folder_data, timeout = 15)
            
            print(f'Response status: {response.status_code}')
            
            if response.status_code in [200, 201]:
                result = response.json()
                folder_id = result.get('id')
                if folder_id:
                    print(f'Carpeta HIL creada con ID: {folder_id}')
                    return folder_id
                else:
                    print('Respuesta exitosa pero sin ID')
                    return None
                    
            elif response.status_code == 409:
                print('Carpeta HIL ya existe (409), buscando...')
                return self.search_hil_folder_exhaustively()       
            else:
                print(f'Error creando carpeta HIL: {response.status_code} - {response.text}')
                return None
                
        except Exception as e:
            print(f'Excepción creando carpeta HIL: {str(e)}')
            return None
    
    def search_hil_folder_exhaustively(self):
        """
        Busca la carpeta HIL de manera exhaustiva
        """
        try:
            print('Realizando búsqueda exhaustiva de carpeta HIL...')
            
            # Método 1: Filtro directo
            try:
                filter_query = "?$filter=displayName eq 'HIL'"
                endpoint = f'/users/{self.graph_client.target_user_email}/mailFolders{filter_query}'
                result = self.graph_client.make_graph_request(endpoint)
                
                if result and 'value' in result and len(result['value']) > 0:
                    folder_id = result['value'][0]['id']
                    print(f'HIL encontrada con filtro: {folder_id}')
                    return folder_id
            except Exception as e:
                print(f'Filtro falló: {str(e)}')
            
            # Método 2: Búsqueda manual en caché
            todas_las_carpetas = self.get_all_folders(force_refresh = True)
            if todas_las_carpetas:
                for folder in todas_las_carpetas:
                    name = folder.get('displayName', '').strip()
                    if name.upper() == 'HIL':
                        folder_id = folder.get('id')
                        print(f'HIL encontrada manualmente: {folder_id}')
                        return folder_id
            
            print('Carpeta HIL no encontrada en búsqueda exhaustiva')
            return None
            
        except Exception as e:
            print(f'Error en búsqueda exhaustiva: {str(e)}')
            return None
    
    def get_folder_name_by_id(self, folder_id):
        """
        Obtiene el nombre de una carpeta dado su ID.
        """
        try:
            if not folder_id:
                return 'UNKNOWN'
            
            # BUSCAR EN CACHÉ PRIMERO
            todas_las_carpetas = self.get_all_folders()
            for folder in todas_las_carpetas:
                if folder.get('id') == folder_id:
                    folder_name = folder.get('displayName', '').strip()
                    print(f'Nombre de carpeta desde caché: "{folder_name}"')
                    return folder_name
                
            # Si no está en caché, consultar directamente
            print(f'Carpeta no en caché, consultando API: {folder_id}')
            folder_data = self.graph_client.make_graph_request(
                f'/users/{self.graph_client.target_user_email}/mailFolders/{folder_id}'
            )

            if folder_data and 'displayName' in folder_data:
                folder_name = folder_data['displayName'].strip()
                print(f'Nombre real de carpeta: "{folder_name}"')
                return folder_name
            else:
                print(f'No se pudo obtener nombre de carpeta para ID: {folder_id}')
                return 'UNKNOWN'
                
        except Exception as e:
            print(f'Error obteniendo nombre de carpeta: {str(e)}')
            return 'UNKNOWN'
    
    def get_folders_for_search(self):
        """
        Obtiene las carpetas donde es más probable encontrar el mensaje
        Prioriza carpetas y limita búsqueda
        """
        try:
            carpetas_busqueda = []
            
            # 1. Obtener carpetas objetivo conocidas
            print('Obteniendo carpetas objetivo para búsqueda...')
            folders = self.get_or_create_target_folders()
            
            # PRIORIDAD ALTA: Carpetas más probables
            carpetas_objetivo = [
                ('no clasificables', 'no clasificables', 'high'),  # 80% de casos
                ('alta/baja', 'alta/baja', 'high'),
                ('no autorizados', 'no autorizados', 'medium')
            ]
            
            for key, display_name, priority in carpetas_objetivo:
                if key in folders:
                    carpetas_busqueda.append({
                        'id': folders[key],
                        'name': display_name,
                        'priority': priority
                    })
            
            # 2. Buscar carpeta "Incidentes" (prioridad alta)
            print('Buscando carpeta "Incidentes"...')
            try:
                todas_las_carpetas = self.get_all_folders()
                for folder in todas_las_carpetas:
                    folder_name = folder.get('displayName', '').strip()
                    folder_name_lower = folder_name.lower()
                    
                    if ('incidente' in folder_name_lower or 
                        folder_name_lower == 'incidentes' or
                        folder_name_lower == 'incident'):
                        
                        carpetas_busqueda.append({
                            'id': folder.get('id'),
                            'name': folder_name,
                            'priority': 'high'
                        })
                        print(f'Carpeta "Incidentes" encontrada: {folder_name}')
                        break
            except Exception as e:
                print(f'Error buscando carpeta Incidentes: {str(e)}')
            
            # 3. Obtener carpetas comunes (prioridad baja)
            carpetas_comunes = [
                ('inbox', 'low'),
                ('sentitems', 'low'),
                ('deleteditems', 'low')
            ]
            
            for carpeta_comun, priority in carpetas_comunes:
                try:
                    folder_data = self.graph_client.make_graph_request(
                        f'/users/{self.graph_client.target_user_email}/mailFolders/{carpeta_comun}'
                    )
                    if folder_data and folder_data.get('id'):
                        carpetas_busqueda.append({
                            'id': folder_data['id'],
                            'name': folder_data.get('displayName', carpeta_comun),
                            'priority': priority
                        })
                except:
                    continue
            
            # 4. Ordenar por prioridad
            priority_order = {'high': 0, 'medium': 1, 'low': 2}
            carpetas_busqueda.sort(key=lambda x: priority_order.get(x['priority'], 3))
            
            print(f'Carpetas para búsqueda: {len(carpetas_busqueda)}')
            for carpeta in carpetas_busqueda:
                print(f'   - {carpeta["name"]} (prioridad: {carpeta["priority"]})')
            
            return carpetas_busqueda
            
        except Exception as e:
            print(f'Error obteniendo carpetas para búsqueda: {str(e)}')
            return []