# src/email_processor.py -> 'Procesamiento de correos electrónicos'

import os
import json
import requests
import traceback
from classifier import classify_email
from src.modules.graph_client import GraphClient
from src.modules.email_search import EmailSearch
from src.modules.folder_manager import FolderManager
from src.modules.email_operations import EmailOperations
from src.modules.email_processing import EmailProcessing

class EmailProcessor:
    def __init__(self, subscription_id=None):
        """
        Inicializa el procesador de emails con inyección de dependencias.

        Args:
            subscription_id (str, optional): ID de suscripción para obtener credenciales
                                            de DynamoDB (multi-tenant).
                                            Si no se proporciona, usa variables de entorno (legacy).
        """
        # Inicializar GraphClient con subscription_id (multi-tenant o legacy)
        self.graph_client = GraphClient(subscription_id=subscription_id)

        # Inyectar GraphClient en todos los módulos dependientes
        self.folder_manager = FolderManager(self.graph_client)
        self.email_search = EmailSearch(self.graph_client, self.folder_manager)
        self.email_operations = EmailOperations(self.graph_client, self.email_search, self.folder_manager)
        self.email_processing = EmailProcessing(self.email_operations)

        # NUEVO: URL del pre-clasificador
        self.pre_classifier_url = os.environ.get('PRE_CLASSIFIER_URL', '')

        # 1. Obtener la cadena de dominios desde la variable de entorno
        dominios_str = os.environ.get('DOMINIO_AUTORIZADO', '')

        if not dominios_str:
            raise ValueError("La variable de entorno DOMINIO_AUTORIZADO no está configurada.")

        # 2. Procesar la cadena para crear una lista de dominios autorizados
        self.dominios_autorizados = [
            d.strip().lower() 
            for d in dominios_str.split(',')
            if d.strip()
        ]

        if not self.dominios_autorizados:
            raise ValueError("No se configuraron dominios válidos en DOMINIO_AUTORIZADO.")
        
        print(f"Dominios autorizados cargados: {self.dominios_autorizados}")
    
    def validate_authorized_domain(self, email_address):
        """
        Valida si el dominio del email está en la lista de dominios autorizados.
        """
        try:
            if not email_address or '@' not in email_address:
                print(f"Dirección de email inválida: {email_address}")
                return False

            # Extraer el dominio y convertirlo a minúsculas
            dominio = email_address.split('@')[1].lower()
            print(f"Dominio extraído: {dominio}")

            if dominio in self.dominios_autorizados:
                print(f"Dominio autorizado: {dominio}")
                return True

            print(f"Dominio no autorizado: {dominio}. Autorizados: {self.dominios_autorizados}")
            return False

        except Exception as e:
            print(f"Error validando dominio: {str(e)}")
            return False

    def is_threaded_email(self, message_data):
        """
        Detecta si un email es parte de una conversación (anidado/threaded).

        Método 1: Verificar headers In-Reply-To y References
        Método 2: Verificar prefijos Re:/Fwd: en subject (con variaciones)

        Args:
            message_data (dict): Datos del mensaje de Graph API

        Returns:
            bool: True si es email anidado, False si es email original
        """
        try:
            # Validar que message_data sea un diccionario
            if not isinstance(message_data, dict):
                print(f"Error: message_data no es un diccionario: {type(message_data)}")
                return False

            # Método 1: Verificar headers In-Reply-To y References
            headers = message_data.get("internetMessageHeaders", [])
            
            # Validar que headers sea una lista
            if not isinstance(headers, list):
                print(f"Advertencia: internetMessageHeaders no es una lista: {type(headers)}")
            else:
                # Verificar headers de forma segura
                reply_headers = ["In-Reply-To", "References"]
                for header in headers:
                    # Validar que header sea un diccionario y tenga la clave "name"
                    if isinstance(header, dict) and "name" in header:
                        header_name = header.get("name", "")
                        if header_name in reply_headers:
                            print(f"Email ANIDADO detectado: tiene header '{header_name}'")
                            return True

            # Método 2: Verificar subject con prefijos de respuesta
            subject = message_data.get("subject", "")
            
            # Validar que subject sea string
            if not isinstance(subject, str):
                print(f"Advertencia: subject no es string: {type(subject)}")
                subject = ""
            
            # Normalizar subject: eliminar espacios al inicio y convertir a mayúsculas para comparación
            subject_upper = subject.strip().upper()
            
            # Prefijos de respuesta (en mayúsculas para comparación)
            reply_prefixes = ["RE:", "FWD:", "FW:", "RES:", "FWD", "RES"]
            
            # Verificar si el subject empieza con algún prefijo
            for prefix in reply_prefixes:
                if subject_upper.startswith(prefix):
                    # Verificar que después del prefijo haya un separador válido (espacio, dos puntos, o nada)
                    if len(subject_upper) == len(prefix) or subject_upper[len(prefix):len(prefix)+1] in [":", " ", ""]:
                        print(f"Email ANIDADO detectado: subject tiene prefijo de respuesta - '{subject[:50]}...'")
                        return True

            print("Email NO anidado (original)")
            return False

        except KeyError as ke:
            print(f"Error detectando threading (clave faltante): {str(ke)}")
            # En caso de error de clave, asumir NO threaded (conservador)
            return False
        except Exception as e:
            print(f"Error detectando threading: {str(e)}")
            print(f"Traceback: {traceback.format_exc()}")
            # En caso de error, asumir NO threaded (conservador)
            return False
    
    # NUEVA FUNCIÓN: Llamar al pre-clasificador
    def call_pre_classifier(self, email_body, sender_email, message_data=None):
        """
        Llama al pre-clasificador (nuevo proyecto) para obtener una segunda opinión.

        Args:
            email_body (str): Cuerpo del email a clasificar.
            sender_email (str): Correo electrónico del remitente.
            message_data (dict): Datos completos del mensaje de Graph API (opcional)

        Returns:
            dict: Respuesta del pre-clasificador o None si hay error
        """
        try:
            if not self.pre_classifier_url:
                print("ADVERTENCIA: PRE_CLASSIFIER_URL no configurada, saltando pre-clasificación")
                return None

            print(f"\n{'='*80}")
            print("LLAMANDO AL PRE-CLASIFICADOR")
            print(f"{'='*80}")
            print(f"URL: {self.pre_classifier_url}")
            print(f"Sender: {sender_email}")
            print(f"Body length: {len(email_body)} caracteres")

            # Detectar si es email anidado
            is_threaded = False
            conversation_id = None

            if message_data:
                is_threaded = self.is_threaded_email(message_data)
                conversation_id = message_data.get("conversationId")
                print(f"Email anidado (is_threaded): {is_threaded}")
                if conversation_id:
                    print(f"Conversation ID: {conversation_id}")

            # Preparar payload
            payload = {
                "email_body": email_body,
                "sender_email": sender_email,
                "is_threaded": is_threaded
            }

            # Agregar conversation_id si está disponible
            if conversation_id:
                payload["conversation_id"] = conversation_id

            print(f"Payload: is_threaded={is_threaded}, conversation_id={conversation_id}")
            
            # Hacer la petición con timeout
            response = requests.post(
                self.pre_classifier_url,
                json=payload,
                headers={'Content-Type': 'application/json'},
                timeout=30  # 30 segundos de timeout
            )
            
            print(f"Response HTTP status: {response.status_code}")

            if response.status_code == 200:
            
                # 1. Intentar parsear la respuesta como JSON
                try:
                    response_json = response.json()
                except json.JSONDecodeError:
                    print("ERROR: La respuesta HTTP 200 no es un JSON válido.")
                    return None

                # 2. Determinar si la respuesta está ANIDADA (formato API Gateway con statusCode y body)
                # Y que el body sea un string (lo que indica que necesita deserialización anidada)
                if all(k in response_json for k in ['statusCode', 'body']) and isinstance(response_json.get('body'), str):
                    
                    print("API Gateway response structure detectada.")
                    api_gateway_response = response_json
                    api_status_code = api_gateway_response.get('statusCode', response.status_code)
                    
                    if api_status_code == 200:
                        # Deserializar el body anidado (flujo original)
                        body_str = api_gateway_response.get('body', '{}')
                        print(f"Body type: {type(body_str)}, Body preview: {body_str[:200]}...")

                        try:
                            result = json.loads(body_str)
                        except json.JSONDecodeError as je:
                            print(f"ERROR: No se pudo parsear el body anidado: {je}")
                            return None
                    else:
                        # API Gateway retornó un error (statusCode != 200)
                        error_body = api_gateway_response.get('body', '{}')
                        try:
                            error_data = json.loads(error_body) if isinstance(error_body, str) else error_body
                            error_msg = error_data.get('error', error_data.get('message', 'Error desconocido'))
                        except:
                            error_msg = error_body
                        
                        print(f"Error del pre-clasificador (API Gateway): {api_status_code} - {error_msg}")
                        return None
                
                else:
                    # 3. La respuesta NO está anidada (es el cuerpo JSON plano del clasificador)
                    print("Respuesta JSON directa detectada (no anidada).")
                    result = response_json # Usar el JSON parseado directamente

                # Lógica de retorno final unificada
                print(f"Pre-clasificador respondió:")
                print(f"  Classification: {result.get('classification', 'N/A')}")
                print(f"  Action: {result.get('action', 'N/A')}")
                print(f"  Confidence: {result.get('confidence', 'N/A')}")

                # Validar que tenga los campos necesarios
                if 'action' not in result or 'classification' not in result:
                    print(f"ADVERTENCIA: Respuesta del Lambda incompleta. Campos presentes: {list(result.keys())}")

                print(f"{'='*80}\n")
                return result
            
            else:
                print(f"Error HTTP del pre-clasificador: {response.status_code} - {response.text}")
                return None
                
        except requests.exceptions.Timeout:
            print(f"ERROR: Timeout llamando al pre-clasificador (30s)")
            return None
        except requests.exceptions.RequestException as e:
            print(f"ERROR: Excepción de red llamando al pre-clasificador: {str(e)}")
            return None
        except Exception as e:
            print(f"ERROR: Excepción inesperada en call_pre_classifier: {str(e)}")
            print(f"Traceback: {traceback.format_exc()}")
            return None
    
    def classify_move_and_process_email(self, message_id, target_lambda_url = None):
        """
        Función principal para clasificar, mover y procesar un email.
        MODIFICADO: Incluye lógica de pre-clasificación para "NO CLASIFICABLE"
        """
        try:
            print(f'\n{"="*100}')
            print(f'PROCESANDO EMAIL (FLUJO OPTIMIZADO): {message_id}')
            print(f'{"="*100}')

            # VALIDACIÓN ANTI-BUCLE COMBINADA (2 requests en 1 función)
            should_process, folder_name, reason = self.email_search.should_process_email(message_id)

            if not should_process:
                print(f'\nSALTANDO EMAIL')
                print(f'Razón: {reason}')
                print(f'Carpeta: {folder_name}')
                print(f'{"="*100}\n')
                return True
            
            print(f'\nEMAIL NECESITA PROCESAMIENTO')
            print(f'Carpeta actual: {folder_name}')
            
            # Obtener carpetas objetivo
            print('\nObteniendo carpetas objetivo...')
            folders = self.folder_manager.get_or_create_target_folders()
            
            if not folders:
                print('No se pudieron obtener las carpetas objetivo')
                return False
            
            # Obtener detalles del email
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

            # Validación del dominio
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

            # NUEVO: VALIDACIÓN TEMPRANA DE THREADING
            # Detectar si es email anidado ANTES de cualquier procesamiento
            print(f'\n{"="*80}')
            print('VALIDACIÓN DE THREADING (DETECCIÓN TEMPRANA)')
            print(f'{"="*80}')

            is_threaded = self.is_threaded_email(message_data)

            if is_threaded:
                print(f'\n{"!"*80}')
                print('EMAIL THREAD/ANIDADO DETECTADO')
                print(f'{"!"*80}')
                print('Asunto: {}'.format(subject))
                print('Razón: Los emails anidados son respuestas/consultas (QUERY)')
                print('Decisión: MOVER A CARPETA HIL')
                print(f'{"!"*80}\n')

                # Obtener o crear carpeta HIL
                print('Obteniendo carpeta HIL...')
                hil_folder_id = self.folder_manager.get_or_create_hil_folder()

                if not hil_folder_id:
                    print('ERROR: No se pudo obtener carpeta HIL')
                    print('Email thread NO procesado')
                    return False

                print(f'Carpeta HIL obtenida: {hil_folder_id}')

                # Mover email a HIL
                print(f'Moviendo email thread a HIL...')
                resultado_move = self.email_operations.move_email_to_folder(message_id, hil_folder_id)

                if resultado_move['success']:
                    print(f'{"="*100}')
                    print(f'EMAIL THREAD MOVIDO A HIL EXITOSAMENTE')
                    print(f'{"="*100}\n')
                    return True
                else:
                    print(f'ERROR moviendo email a HIL: {resultado_move.get("error", "Desconocido")}')
                    return False

            print('Email NO es thread - Continuar con procesamiento normal\n')

            # Clasificación
            print('Clasificando email...')
            body_plain = self.email_processing.extract_plain_text_from_html(body) if body else ''
            body_for_classifier = self.email_processing.clean_email_body(body_plain)
            
            email_content = f"Subject: {subject}\n\nFrom: {sender}\n\n{body_for_classifier}"
            
            classification = classify_email(email_content)
            print(f'Clasificación: {classification}')
            
            # *** DETERMINAR DESTINO - AQUÍ ESTÁ EL CAMBIO CRÍTICO ***
            classification_lower = classification.lower().strip()
            
            if 'alta/baja' in classification_lower:
                # ============================================================
                # FLUJO ALTA/BAJA - SIN CAMBIOS
                # ============================================================
                print(f'\nFLUJO: ALTA/BAJA')
                target_folder = 'alta/baja'
                should_send_to_lambda = False
                should_move_to_folder = True
                print('   - NO enviar a API externa')
                print('   - SÍ mover a carpeta "alta/baja')
                
            else:
                # ============================================================
                # FLUJO NO CLASIFICABLE - AQUÍ ESTÁ EL CAMBIO
                # ============================================================
                print(f'\nFLUJO: NO CLASIFICABLE')
                print('Iniciando consulta con pre-clasificador...')

                # NUEVO: Llamar al pre-clasificador con datos del mensaje para detectar threading
                pre_classifier_result = self.call_pre_classifier(body_for_classifier, sender, message_data)
                
                if pre_classifier_result:
                    # El pre-clasificador respondió
                    pre_action = pre_classifier_result.get('action', '')
                    pre_classification = pre_classifier_result.get('classification', '')
                    pre_confidence = pre_classifier_result.get('confidence', 0.0)

                    print(f"\n{'='*80}")
                    print("DECISIÓN BASADA EN PRE-CLASIFICADOR")
                    print(f"{'='*80}")
                    print(f"Pre-clasificación: {pre_classification}")
                    print(f"Action: {pre_action}")
                    print(f"Confidence: {pre_confidence}")

                    # DECISIÓN: Solo SEND_TO_EMAIL_CLASSIFIER continúa el flujo
                    # Cualquier otra acción (QUERY, UNCERTAIN, etc.) detiene el flujo
                    if pre_action == "SEND_TO_EMAIL_CLASSIFIER":
                        # *** CONTINUAR CON FLUJO ACTUAL (TICKET) ***
                        print("\nCONTINUANDO con flujo original (TICKET):")
                        print("  - Enviar a API externa (Lambda destino)")
                        print("  - Mover a carpeta 'no clasificables'")
                        print(f"  - Razón: Pre-clasificador detectó TICKET con confianza {pre_confidence}")

                        target_folder = 'no clasificables'
                        should_send_to_lambda = True
                        should_move_to_folder = True

                    elif pre_action in ["QUERY", "SEND_TO_QUERY_PROCESSOR"]:
                        # *** MOVER A HIL - Es una CONSULTA ***
                        print(f'\n{"!"*80}')
                        print(f'QUERY/CONSULTA DETECTADA POR PRE-CLASIFICADOR')
                        print(f'{"!"*80}')
                        print(f'   - Clasificación: {pre_classification}')
                        print(f'   - Action: {pre_action}')
                        print(f'   - Confianza: {pre_confidence}')
                        print(f'   - Decisión: MOVER A CARPETA HIL')
                        if 'RecId' in pre_classifier_result:
                            print(f'   - RecId: {pre_classifier_result.get("RecId")}')
                            print(f'   - Sender: {pre_classifier_result.get("sender")}')

                        # Obtener o crear carpeta HIL
                        print('\nObteniendo carpeta HIL...')
                        hil_folder_id = self.folder_manager.get_or_create_hil_folder()

                        if not hil_folder_id:
                            print('ERROR: No se pudo obtener carpeta HIL')
                            print('Email QUERY NO procesado')
                            return False

                        print(f'Carpeta HIL obtenida: {hil_folder_id}')

                        # Mover email a HIL
                        print(f'Moviendo email QUERY a HIL...')
                        resultado_move = self.email_operations.move_email_to_folder(message_id, hil_folder_id)

                        if resultado_move['success']:
                            print(f'{"="*100}')
                            print(f'EMAIL QUERY MOVIDO A HIL EXITOSAMENTE')
                            print(f'{"="*100}\n')
                            return True
                        else:
                            print(f'ERROR moviendo email a HIL: {resultado_move.get("error", "Desconocido")}')
                            return False

                    elif pre_action in ["UNCERTAIN", "ERROR"]:
                        # *** FALLBACK - Continuar con flujo original ***
                        print(f'\nPre-clasificador INCIERTO o ERROR')
                        print(f'   - Action: {pre_action}')
                        print(f'   - Fallback: Continuar con flujo original')
                        reason = pre_classifier_result.get('reason', pre_classifier_result.get('error', 'Sin razón'))
                        print(f'   - Razón: {reason}')

                        target_folder = 'no clasificables'
                        should_send_to_lambda = True
                        should_move_to_folder = True

                    else:
                        # *** ACCIÓN DESCONOCIDA - Fallback seguro ***
                        print(f'\nACCIÓN DESCONOCIDA del pre-clasificador: {pre_action}')
                        print(f'   - Fallback: Continuar con flujo original por seguridad')

                        target_folder = 'no clasificables'
                        should_send_to_lambda = True
                        should_move_to_folder = True
                        
                else:
                    print('\nPre-clasificador no respondió (fallback)')
                    print('   - Continuar con flujo original')
                    
                    # Fallback: continuar con flujo original
                    target_folder = 'no clasificables'
                    should_send_to_lambda = True
                    should_move_to_folder = True
            
            # *** VALIDAR QUE EXISTA LA CARPETA OBJETIVO ***
            if should_move_to_folder:
                if target_folder not in folders:
                    print(f'ERROR: Carpeta "{target_folder}" no disponible')
                    return False
                
                # *** MOVER EMAIL Y CAPTURAR NUEVO ID ***
                print(f'Moviendo email a: "{target_folder}"')
                #resultado_move = self.email_operations.move_email_to_folder(message_id, folders[target_folder])
                resultado_move = self.email_operations.move_email_fast(
                    message_id, 
                    folders[target_folder]
                )

                if not resultado_move['success']:
                    print(f'Error moviendo email a "{target_folder}": {resultado_move["error"]}')
                    return False
                
                # *** USAR EL NUEVO ID PARA EL JSON ***
                nuevo_message_id = resultado_move['id_nuevo']
                print(f'Email movido exitosamente a "{target_folder}"')
                print(f'ID original: {message_id}')
                print(f'ID nuevo: {nuevo_message_id}')
            else:
                nuevo_message_id = message_id
                print(f'Email NO se movió, permanece en ubicación actual')
            
            # *** ENVIAR A LAMBDA DESTINO (SOLO SI CORRESPONDE) ***
            if should_send_to_lambda and target_lambda_url:
                print('Preparando datos para lambda destino con NUEVO ID...')
                
                email_data = self.email_processing.prepare_data_for_destination_lambda(
                    email_completo, 
                    body_for_classifier, 
                    nuevo_message_id
                )
                
                if email_data:
                    if self.email_processing.send_to_destination_lambda(email_data, target_lambda_url):
                        print('Datos enviados al lambda destino con nuevo ID')
                    else:
                        print('Error enviando al lambda destino')
            elif should_send_to_lambda and not target_lambda_url:
                print('ADVERTENCIA: should_send_to_lambda=True pero target_lambda_url no configurada')
            
            print(f'\n{"="*100}')
            print(f'PROCESAMIENTO COMPLETADO')
            print(f'{"="*100}\n')
            return True
                    
        except Exception as e:
            print(f'Error procesando email: {str(e)}')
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
                
                if '/Messages/' in resource:
                    message_id = resource.split('/Messages/')[-1]
                elif '/messages/' in resource:
                    message_id = resource.split('/messages/')[-1]
                elif resource and '/' not in resource:
                    message_id = resource
                elif 'resourceData' in notification:
                    resource_data = notification.get('resourceData', {})
                    message_id = resource_data.get('id') or resource_data.get('Id')
                
                if not message_id:
                    print(f"No se pudo extraer message_id")
                    results["fallidas"] += 1
                    results["detalles"].append({
                        "notificacion": i,
                        "status": "failed",
                        "error": "No se pudo extraer message_id"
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
        Procesa solicitud de movimiento a HIL con búsqueda optimizada
        
        Usa move_email_to_improved_hil() que implementa:
        - Retry para eventual consistency
        - Búsqueda priorizada en carpetas
        - Límites estrictos de páginas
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
            
            # Validar estructura
            if not isinstance(request_data, dict):
                return {
                    'success': False,
                    'error': 'request_data debe ser un objeto JSON válido'
                }
            
            # Determinar IDs
            message_ids = []
            
            if 'message_id' in request_data:
                single_id = request_data['message_id']
                if isinstance(single_id, str) and single_id.strip():
                    message_ids = [single_id.strip()]
                else:
                    return {
                        'success': False,
                        'error': 'message_id debe ser un string no vacío'
                    }
                    
            elif 'message_ids' in request_data:
                ids_list = request_data['message_ids']
                
                if not isinstance(ids_list, list):
                    return {
                        'success': False,
                        'error': 'message_ids debe ser una lista'
                    }
                
                for mid in ids_list:
                    if isinstance(mid, str) and mid.strip():
                        message_ids.append(mid.strip())
                    else:
                        print(f'ID inválido ignorado: {mid}')
                        
                if not message_ids:
                    return {
                        'success': False,
                        'error': 'No se encontraron message_ids válidos'
                    }
            else:
                return {
                    'success': False,
                    'error': 'Se requiere "message_id" o "message_ids" en el body'
                }
            
            results["total_solicitados"] = len(message_ids)
            print(f'\nProcesando {len(message_ids)} emails para mover a HIL')
            
            # Validar token
            if self.graph_client and not self.graph_client._access_token:
                print("Token no presente, obteniendo...")
                try:
                    self.graph_client._get_access_token()
                    print(f"Token obtenido")
                except Exception as e:
                    print(f"ERROR obteniendo token: {str(e)}")
                    return {
                        'success': False,
                        'error': f'Error obteniendo token: {str(e)}'
                    }
                        
            # Procesar cada email
            for i, message_id in enumerate(message_ids, 1):
                print(f'[{i}/{len(message_ids)}] Procesando: {message_id}')
                
                # Validar formato del ID
                if not message_id or len(message_id) < 10:
                    error_msg = f"ID inválido: '{message_id}'"
                    print(f"{error_msg}")
                    results["fallidos"] += 1
                    results["detalles"].append({
                        "message_id": message_id,
                        "success": False,
                        "error": error_msg,
                        "error_type": "invalid_id_format"
                    })
                    continue
                
                # Mover con búsqueda optimizada
                try:
                    resultado = self.email_operations.move_email_to_improved_hil(message_id)
                    
                    if resultado['success']:
                        results["exitosos"] += 1
                        print(f"Email {i} movido exitosamente")
                    else:
                        results["fallidos"] += 1
                        print(f"Error moviendo email {i}")
                        
                        # Categorizar error
                        error_msg = resultado.get('error', '').lower()
                        if 'not found' in error_msg:
                            resultado['error_type'] = 'message_not_found'
                        elif 'token' in error_msg:
                            resultado['error_type'] = 'auth_error'
                        elif 'carpeta' in error_msg or 'folder' in error_msg:
                            resultado['error_type'] = 'folder_error'
                        else:
                            resultado['error_type'] = 'unknown_error'
                    
                    results["detalles"].append(resultado)
                    
                except Exception as e:
                    error_msg = f"Excepción: {str(e)}"
                    print(f"{error_msg}")
                    results["fallidos"] += 1
                    results["detalles"].append({
                        "message_id": message_id,
                        "success": False,
                        "error": error_msg,
                        "error_type": "processing_exception"
                    })
            
            # Generar resumen de errores
            error_types = {}
            search_methods = {}
            
            for detalle in results["detalles"]:
                if not detalle.get('success', True):
                    error_type = detalle.get('error_type', 'unknown')
                    error_types[error_type] = error_types.get(error_type, 0) + 1
                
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
            print(f"\n=== RESUMEN FINAL ===")
            print(f"Total solicitados: {results['total_solicitados']}")
            print(f"Exitosos: {results['exitosos']}")
            print(f"Fallidos: {results['fallidos']}")
            
            if results.get("metodos_busqueda_exitosos"):
                print('\nMétodos de búsqueda exitosos:')
                for metodo in results["metodos_busqueda_exitosos"]:
                    print(f'   - {metodo["metodo"]}: {metodo["cantidad"]} casos')
            
            if results.get("errores_comunes"):
                print('\nErrores más comunes:')
                for error in results["errores_comunes"]:
                    print(f'   - {error["tipo"]}: {error["cantidad"]} casos')
            
            success_rate = results['exitosos'] / results['total_solicitados'] if results['total_solicitados'] > 0 else 0
            
            return {
                'success': True,
                'summary': results,
                'success_rate': success_rate,
                'message': f"Procesados {results['total_solicitados']} emails: {results['exitosos']} exitosos, {results['fallidos']} fallidos"
            }
            
        except Exception as e:
            error_msg = f'Error crítico: {str(e)}'
            print(f'\n{error_msg}')
            print(f'Traceback: {traceback.format_exc()}')
            return {
                'success': False,
                'error': error_msg,
                'error_type': 'critical_exception'
            }