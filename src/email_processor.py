# src/email_processor.py -> 'Procesamiento de correos electrónicos'

import os
import json
from classifier import classify_email
from src.modules.graph_client import GraphClient
from src.modules.email_search import EmailSearch
from src.modules.folder_manager import FolderManager
from src.modules.email_operations import EmailOperations
from src.modules.email_processing import EmailProcessing

class EmailProcessor:
    def __init__(self):
        # Inicializar GraphClient
        self.graph_client = GraphClient()
        self.email_search = EmailSearch()
        self.folder_manager = FolderManager()
        self.email_operations = EmailOperations()
        self.email_processing = EmailProcessing()

        # Dominio autorizado
        self.dominio_autorizado = os.environ.get('DOMINIO_AUTORIZADO')

        if not self.dominio_autorizado:
            raise ValueError("DOMINIO_AUTORIZADO debe estar configurado en las variables de entorno")

    def validate_authorized_domain(self, email_address):
        """
        Valida si el dominio del email está en la lista de dominios autorizados.
        """
        try:
            if not email_address or '@' not in email_address:
                print(f"Dirección de email inválida: {email_address}")
                return False
            
            # Extraer el dominio
            dominio = email_address.split('@')[1].lower()
            print(f"Dominio extraído: {dominio}")

            # Comparar directamente con el dominio autorizado
            if dominio == self.dominio_autorizado.lower().strip():
                print(f"Dominio autorizado: {dominio}")
                return True
            
            print(f"Dominio no autorizado: {dominio}")
            return False
        
        except Exception as e:
            print(f"Error validando dominio: {str(e)}")
            return False

    def classify_move_and_process_email(self, message_id, target_lambda_url = None):
        """
        Función principal para clasificar, mover y procesar un email.
        """
        try:
            print(f"Procesando email: {message_id}")

            # *** VALIDACIONES EXISTENTES ***
            if not self.email_search.email_comes_from_inbox(message_id):
                print(f"SALTANDO - Email no está en inbox")
                return True
            
            if self.email_search.email_already_processed(message_id):
                print(f"SALTANDO - Email ya está en carpeta objetivo")
                return True
            
            print(f"Email necesita procesamiento - Continuando...")
            
            # *** OBTENER CARPETAS ***
            print('Obteniendo/creando carpetas objetivo...')
            folders = self.folder_manager.get_or_create_target_folders()
            
            if not folders:
                print('No se pudieron obtener/crear las carpetas objetivo')
                return False
            
            # *** OBTENER DETALLES DEL EMAIL (ANTES del movimiento) ***
            email_completo = self.email_operations.get_full_email(message_id)
            if not email_completo:
                print(f'No se pudo obtener el email completo {message_id}')
                return False
            
            message_data = email_completo['message']
            subject = message_data.get('subject', 'Sin asunto')
            body = message_data.get('body', {}).get('content', '')
            sender = 'Desconocido'
            
            if message_data.get('from') and message_data['from'].get('emailAddress'):
                sender = message_data['from']['emailAddress'].get('address', 'Desconocido')
            
            print(f'Asunto: {subject}')
            print(f'De: {sender}')

            # *** VALIDACIÓN DEL DOMINIO ***
            if not self.validate_authorized_domain(sender):
                print(f"Dominio no autorizado: {sender}")
                if 'no autorizados' in folders:
                    resultado_move = self.email_operations.move_email_to_folder(message_id, folders['no autorizados'])
                    if resultado_move['success']:
                        print('Email movido a "no autorizados"')
                        return True
                    else:
                        print('Error moviendo email a "no autorizados"')
                        return False
                else:
                    print('ERROR: Carpeta "no autorizados" no disponible')
                    return False
            
            # *** CLASIFICACIÓN ***
            print('Enviando al clasificador...')
            body_plain = self.email_processing.extract_plain_text_from_html(body) if body else ''
            body_for_classifier = self.email_processing.clean_email_body(body_plain) # ← AGREGAR LIMPIEZA
            print(f"Texto para clasificador: '{body_for_classifier}'")
            
            email_content = f"Subject: {subject}\n\nFrom: {sender}\n\n{body}"
            
            classification = classify_email(email_content)
            print(f'Clasificación: {classification}')
            
            # *** DETERMINAR DESTINO ***
            classification_lower = classification.lower().strip()
            
            if 'alta/baja' in classification_lower:
                target_folder = 'alta/baja'
                should_send_to_lambda = False
                print('Destino: "alta/baja" - NO enviar a lambda')
            else:
                target_folder = 'no clasificables'
                should_send_to_lambda = True
                print('Destino: "no clasificables" - SI enviar a lambda')
            
            if target_folder not in folders:
                print(f'ERROR: Carpeta "{target_folder}" no disponible')
                return False
            
            # *** MOVER EMAIL Y CAPTURAR NUEVO ID ***
            print(f'Moviendo email a: "{target_folder}"')
            resultado_move = self.email_operations.move_email_to_folder(message_id, folders[target_folder])

            if not resultado_move['success']:
                print(f'Error moviendo email a "{target_folder}": {resultado_move["error"]}')
                return False
            
            # *** USAR EL NUEVO ID PARA EL JSON ***
            nuevo_message_id = resultado_move['id_nuevo']
            print(f'Email movido exitosamente a "{target_folder}"')
            print(f'ID original: {message_id}')
            print(f'ID nuevo: {nuevo_message_id}')
            
            # *** ENVIAR A LAMBDA DESTINO (usando el NUEVO ID) ***
            if should_send_to_lambda and target_lambda_url:
                print('Preparando datos para lambda destino con NUEVO ID...')
                
                # IMPORTANTE: Usar el email_completo original pero con el NUEVO ID
                email_data = self.email_processing.prepare_data_for_destination_lambda(
                    email_completo, 
                    body_for_classifier, 
                    nuevo_message_id  # ← Usar el nuevo ID aquí
                )
                
                if email_data:
                    if self.email_processing.send_to_destination_lambda(email_data, target_lambda_url):
                        print('Datos enviados al lambda destino con nuevo ID')
                    else:
                        print('Error enviando al lambda destino')
            
            return True
                    
        except Exception as e:
            print(f'Error procesando email: {str(e)}')
            import traceback
            print(f'Traceback: {traceback.format_exc()}')
            return False
    
    def process_notifications(self, notifications, target_lambda_url = None):
        """
        Procesa las notificaciones recibidas y las envía al lambda de destino si es necesario.
        """
        results = {
            "procesadas": 0,
            "exitosas": 0,
            "fallidas": 0,
            "enviadas_lambda": 0,
            "detalles": []
        }
        
        print(f"Procesando {len(notifications)} notificaciones")
        
        for i, notification in enumerate(notifications, 1):
            try:
                print(f"\nProcesando notificación {i}/{len(notifications)}")
                
                # Extraer información básica
                resource = notification.get('resource', '')
                change_type = notification.get('changeType', '')
                
                print(f"Tipo de cambio: {change_type}")
                print(f"Recurso: {resource}")
                
                # Solo procesar emails nuevos
                if change_type != 'created':
                    print(f"Tipo de cambio no soportado: {change_type}")
                    continue
                
                # EXTRACCIÓN MEJORADA DE MESSAGE_ID
                message_id = None
                
                # Método 1: Formato Users/{userId}/Messages/{messageId} 
                if '/Messages/' in resource:
                    message_id = resource.split('/Messages/')[-1]
                    print(f"Message ID extraído (método 1): {message_id}")
                
                # Método 2: Formato estándar me/mailFolders/inbox/messages/{id}
                if '/messages/' in resource:
                    message_id = resource.split('/messages/')[-1]
                    print(f"Message ID extraído (método 2): {message_id}")
                
                # Método 3: Si el resource ES directamente el message_id
                elif resource and not '/' in resource:
                    message_id = resource
                    print(f"Message ID directo (método 3): {message_id}")
                
                # Método 4: Usar resourceData si está disponible
                elif 'resourceData' in notification:
                    resource_data = notification.get('resourceData', {})
                    message_id = resource_data.get('id') or resource_data.get('Id')
                    if message_id:
                        print(f"Message ID de resourceData (método 4): {message_id}")
                
                if not message_id:
                    print(f"No se pudo extraer message_id del recurso: {resource}")
                    print(f"Notificación completa: {json.dumps(notification, indent=2)}")
                    results["fallidas"] += 1
                    results["detalles"].append({
                        "notificacion": i,
                        "status": "failed",
                        "error": "No se pudo extraer message_id",
                        "resource": resource
                    })
                    continue
                
                # Procesar el email
                print(f"Intentando procesar message_id: {message_id}")
                
                if self.classify_move_and_process_email(message_id, target_lambda_url):
                    results["exitosas"] += 1
                    results["detalles"].append({
                        "notificacion": i,
                        "message_id": message_id,
                        "status": "success"
                    })
                    print(f"Notificación {i} procesada exitosamente")
                else:
                    results["fallidas"] += 1
                    results["detalles"].append({
                        "notificacion": i,
                        "message_id": message_id,
                        "status": "failed",
                        "error": "Error en clasificar_y_mover_email"
                    })
                    print(f"Error procesando notificación {i}")
                
                results["procesadas"] += 1
                
            except Exception as e:
                print(f"Error procesando notificación {i}: {str(e)}")
                results["fallidas"] += 1
                results["detalles"].append({
                    "notificacion": i,
                    "status": "failed",
                    "error": str(e)
                })
        
        print(f"\nResumen:")
        print(f"Procesadas: {results['procesadas']}")
        print(f"Exitosas: {results['exitosas']}")  
        print(f"Enviadas a lambda: {results['enviadas_lambda']}")
        print(f"Fallidas: {results['fallidas']}")
        
        return results

    def process_hil_move_request_enhanced(self, request_data):
        """
        Procesa una solicitud de movimiento a HIL con lógica mejorada.
        """
        try:
            print("=== PROCESANDO SOLICITUD MOVER A HIL (VERSIÓN MEJORADA) ===")
            print(f"Datos recibidos: {request_data}")
            
            results = {
                "total_solicitados": 0,
                "exitosos": 0,
                "fallidos": 0,
                "detalles": [],
                "errores_comunes": []
            }
            
            # Validar estructura de la petición
            if not isinstance(request_data, dict):
                return {
                    'success': False,
                    'error': 'request_data debe ser un objeto JSON válido'
                }
            
            # Determinar si es un solo ID o una lista
            message_ids = []
            
            if 'message_id' in request_data:
                # Un solo email
                single_id = request_data['message_id']
                if isinstance(single_id, str) and single_id.strip():
                    message_ids = [single_id.strip()]
                else:
                    return {
                        'success': False,
                        'error': 'message_id debe ser un string no vacío'
                    }
                    
            elif 'message_ids' in request_data:
                # Lista de emails
                ids_list = request_data['message_ids']
                
                if not isinstance(ids_list, list):
                    return {
                        'success': False,
                        'error': 'message_ids debe ser una lista'
                    }
                
                # Filtrar IDs válidos
                for mid in ids_list:
                    if isinstance(mid, str) and mid.strip():
                        message_ids.append(mid.strip())
                    else:
                        print(f'ID inválido ignorado: {mid}')
                        
                if not message_ids:
                    return {
                        'success': False,
                        'error': 'No se encontraron message_ids válidos en la lista'
                    }
            else:
                return {
                    'success': False,
                    'error': 'Se requiere "message_id" (string) o "message_ids" (array) en el body'
                }
            
            results["total_solicitados"] = len(message_ids)
            print(f"Procesando {len(message_ids)} emails para mover a HIL (con búsqueda mejorada)")
            
            # Validar token antes de procesar
            # Forzar obtención del token si no existe
            if self.graph_client:
                if not self.graph_client._access_token:
                    print("ADVERTENCIA: Token no presente, intentando obtener token...")
                    try:
                        # Forzar obtención del token
                        token = self.graph_client._get_access_token()
                        print(f"Token obtenido exitosamente: {bool(token)}")
                        print(f"Token length: {len(token) if token else 0}")
                    except Exception as e:
                        print(f"ERROR CRÍTICO obteniendo token: {str(e)}")
                        import traceback
                        print(f"Traceback: {traceback.format_exc()}")
                        return {
                            'success': False,
                            'error': f'Error obteniendo token de acceso: {str(e)}',
                            'details': 'Verificar CLIENT_ID, CLIENT_SECRET, TENANT_ID en variables de entorno'
                        }
                else:
                    print(f"Token ya presente, length: {len(self.graph_client._access_token)}")
            
            print(f"DEBUG - Access token presente DESPUÉS: {bool(self.graph_client._access_token) if self.graph_client else False}")
            
            # Procesar cada email individualmente usando el método mejorado
            for i, message_id in enumerate(message_ids, 1):
                print(f"\n--- Procesando email {i}/{len(message_ids)}: {message_id} (VERSIÓN MEJORADA) ---")
                
                # Validar formato del ID
                if not message_id or len(message_id) < 10:  # IDs de Graph son largos
                    error_msg = f"ID de mensaje muy corto o inválido: '{message_id}'"
                    print(f"{error_msg}")
                    results["fallidos"] += 1
                    results["detalles"].append({
                        "message_id": message_id,
                        "success": False,
                        "error": error_msg,
                        "error_type": "invalid_id_format"
                    })
                    continue
                
                # Intentar mover el email usando el método mejorado
                try:
                    resultado = self.email_operations.move_email_to_improved_hil(message_id)
                    
                    if resultado['success']:
                        results["exitosos"] += 1
                        print(f"Email {i} movido exitosamente (método: {resultado.get('search_method', 'unknown')})")
                    else:
                        results["fallidos"] += 1
                        print(f"Error moviendo email {i}: {resultado.get('error', 'Error desconocido')}")
                        
                        # Categorizar errores comunes
                        error_msg = resultado.get('error', '').lower()
                        if 'not found' in error_msg or 'no encontrado' in error_msg:
                            resultado['error_type'] = 'message_not_found'
                        elif 'token' in error_msg or 'authorization' in error_msg:
                            resultado['error_type'] = 'auth_error'
                        elif 'carpeta' in error_msg or 'folder' in error_msg:
                            resultado['error_type'] = 'folder_error'
                        elif 'exhaustiva' in error_msg:
                            resultado['error_type'] = 'exhaustive_search_failed'
                        else:
                            resultado['error_type'] = 'unknown_error'
                    
                    results["detalles"].append(resultado)
                    
                except Exception as e:
                    error_msg = f"Excepción procesando email: {str(e)}"
                    print(f"{error_msg}")
                    results["fallidos"] += 1
                    results["detalles"].append({
                        "message_id": message_id,
                        "success": False,
                        "error": error_msg,
                        "error_type": "processing_exception"
                    })
            
            # Generar resumen de errores comunes
            error_types = {}
            search_methods = {}
            
            for detalle in results["detalles"]:
                # Contar errores
                if not detalle.get('success', True):
                    error_type = detalle.get('error_type', 'unknown')
                    error_types[error_type] = error_types.get(error_type, 0) + 1
                
                # Contar métodos de búsqueda exitosos
                if detalle.get('success', False):
                    search_method = detalle.get('search_method', 'unknown')
                    search_methods[search_method] = search_methods.get(search_method, 0) + 1
            
            if error_types:
                results["errores_comunes"] = [
                    {"tipo": tipo, "cantidad": cantidad} 
                    for tipo, cantidad in error_types.items()
                ]
            
            if search_methods:
                results["metodos_busqueda_exitosos"] = [
                    {"metodo": metodo, "cantidad": cantidad}
                    for metodo, cantidad in search_methods.items()
                ]
            
            # Log del resumen final
            print(f"\n=== RESUMEN FINAL (VERSIÓN MEJORADA) ===")
            print(f"Total solicitados: {results['total_solicitados']}")
            print(f"Exitosos: {results['exitosos']}")
            print(f"Fallidos: {results['fallidos']}")
            
            if results.get("metodos_busqueda_exitosos"):
                print("Métodos de búsqueda exitosos:")
                for metodo in results["metodos_busqueda_exitosos"]:
                    print(f"   - {metodo['metodo']}: {metodo['cantidad']} casos")
            
            if results.get("errores_comunes"):
                print("Errores más comunes:")
                for error in results["errores_comunes"]:
                    print(f"   - {error['tipo']}: {error['cantidad']} casos")
            
            # Determinar si la operación fue exitosa en general
            success_rate = results['exitosos'] / results['total_solicitados'] if results['total_solicitados'] > 0 else 0
            
            return {
                'success': True,
                'summary': results,
                'success_rate': success_rate,
                'message': f"Procesados {results['total_solicitados']} emails: {results['exitosos']} exitosos, {results['fallidos']} fallidos (búsqueda mejorada)",
                'improvement_notes': [
                    "Utiliza búsqueda paginada para encontrar mensajes en carpetas 'escondidas'",
                    "Busca en múltiples carpetas objetivo prioritarias",
                    "Implementa métodos de búsqueda de respaldo",
                    "Proporciona información detallada sobre métodos de búsqueda utilizados"
                ]
            }
            
        except Exception as e:
            error_msg = f'Error crítico en procesar_solicitud_mover_a_hil_mejorado: {str(e)}'
            print(f'{error_msg}')
            import traceback
            print(f'Traceback: {traceback.format_exc()}')
            return {
                'success': False,
                'error': error_msg,
                'error_type': 'critical_exception'
            }

# Instancia global para Lambda
email_processor = EmailProcessor()