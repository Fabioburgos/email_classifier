# src/modules/email_processing.py -> 'Procesamiento y transformación de emails'

import re
import json
import datetime
import requests
from .email_operations import EmailOperations
from utils.email_normalizer import EmailBodyNormalizer
from utils.email_conversation_parser import extract_email_history


class EmailProcessing:
    def __init__(self):
        self.normalizer = EmailBodyNormalizer()
        self.email_operations = EmailOperations()

    def extract_plain_text_from_html(self, html_content):
        """
        Extrae texto plano de contenido HTML.
        """
        try:
            if not html_content:
                return ''
            
            # Remover tags HTML básicos
            text = re.sub(r'<[^>]+>', '', html_content)

            # Decodificar entidades HTML comunes
            text = text.replace('&nbsp;', ' ')
            text = text.replace('&amp;', '&')
            text = text.replace('&lt;', '<')
            text = text.replace('&gt;', '>')
            text = text.replace('&quot;', '"')

            # Limpiar espacios múltiples
            text = re.sub(r'\s+', ' ', text)
            return text.strip()
        except Exception as e:
            print(f"Error extrayendo texto plano: {str(e)}")
            return html_content
    
    def clean_email_body(self, body_text):
        """
        NUEVA FUNCIÓN: Limpia el cuerpo del email eliminando firmas empresariales.
        
        Args:
            body_text (str): Texto del cuerpo del email
            
        Returns:
            str: Texto limpio sin firmas ni disclaimers
        """
        try:
            if not body_text:
                return ''
            
            print(f"\n{'='*80}")
            print("LIMPIANDO CUERPO DE EMAIL")
            print(f"{'='*80}")
            print(f"Longitud original: {len(body_text)} caracteres")
            
            # Usar el normalizador para limpiar el texto
            normalized_data = self.normalizer.normalize_email_body(body_text)
            
            # Obtener el texto normalizado (sin firmas, sin acentos, sin ruido)
            cleaned_text = normalized_data['texto_normalizado']
            
            print(f"Longitud limpia: {len(cleaned_text)} caracteres")
            print(f"Reducción: {normalized_data['estadisticas']['reduccion_porcentaje']:.1f}%")
            print(f"\nTexto limpio: {cleaned_text[:200]}...")
            
            return cleaned_text
            
        except Exception as e:
            print(f"Error limpiando cuerpo de email: {str(e)}")
            # En caso de error, devolver el texto original
            return body_text

    def extract_nested_email_history(self, body_html, body_plain = None):
        """
        Extrae el historial de correos electrónicos anidados del cuerpo del mensaje.
        """
        try:
            print("=== EXTRAYENDO HISTORIAL CON PARSER ROBUSTO ===")
            
            if not body_html and not body_plain:
                print("No hay contenido para extraer historial")
                return []
            
            # Usar el nuevo parser robusto
            messages = extract_email_history(body_html, body_plain)
            
            if not messages:
                print("No se encontró historial de conversación")
                return []
            
            print(f"Historial extraído: {len(messages)} mensajes")
            
            # LOG DETALLADO para debugging - ARREGLADO
            for i, msg in enumerate(messages, 1):
                print(f"Mensaje {i}:")
                print(f"De: {msg.get('from', 'Desconocido')}")
                
                # ARREGLAR el error del subject - usar get con valor por defecto y validar
                subject = msg.get('subject') or 'Sin asunto'
                subject_preview = subject[:50] + "..." if len(subject) > 50 else subject
                print(f"Asunto: {subject_preview}")
                
                print(f"Cliente: {msg.get('client_type', 'Unknown')}")
                
                # ARREGLAR el error del content - usar get con valor por defecto y validar
                content = msg.get('content') or ''
                content_preview = content[:100] + "..." if len(content) > 100 else content
                print(f"Contenido: {content_preview}")
                
                print(f"Headers detectados: {msg.get('has_headers', False)}")
                print(f"Secuencia: {msg.get('sequence', i)}")
            
            # RETORNAR SOLO EL CONTENIDO como lo espera el sistema actual
            contenido_simple = []
            
            for msg in messages:
                content = msg.get('content')
                if content and len(content.strip()) > 10:
                    contenido_simple.append(content.strip())
            
            print(f"Retornando {len(contenido_simple)} mensajes de historial")
            
            # LOGGING ADICIONAL para debug
            if contenido_simple:
                print("=== CONTENIDO EXTRAÍDO ===")
                for i, contenido in enumerate(contenido_simple, 1):
                    preview = contenido[:100] + "..." if len(contenido) > 100 else contenido
                    print(f"Historial {i}: {preview}")
            
            return contenido_simple
            
        except Exception as e:
            print(f"Error extrayendo historial con parser robusto: {str(e)}")
            import traceback
            print(f"Traceback: {traceback.format_exc()}")
            return []
    
    def prepare_data_for_destination_lambda(self, email_completo, body_for_classifier, nuevo_message_id):
        """
        Prepara los datos en el formato exacto esperado por el lambda destino.
        """
        try:
            message = email_completo['message']
            attachments = email_completo['attachments']
 
            # 1. Extraer ID del mensaje
            message_id = str(nuevo_message_id)
            print(f"PREPARANDO JSON CON NUEVO ID: {message_id}")
           
            # 2. Extraer from address
            from_address = 'Desconocido'
            if message.get('from') and message['from'].get('emailAddress'):
                from_address = message['from']['emailAddress'].get('address', 'Desconocido')
           
            # 3. Extraer body content
            body_content = message.get('body', {})
            body_html = body_content.get('content', '') if body_content.get('contentType') == 'html' else ''
            
            # 4. bodyPlain: CRÍTICO - Limpiar el texto antes de enviarlo
            print(f"\n{'='*80}")
            print("PREPARANDO BODY PLAIN PARA API EXTERNA")
            print(f"{'='*80}")

            # Si tenemos el body del clasificador (ya limpio), usarlo
            if body_for_classifier:
                print("Usando body del clasificador (ya limpio)")
                body_plain = body_for_classifier
            # Si no, extraer del HTML y limpiar
            elif body_html:
                print("Extrayendo texto de HTML y limpiando...")
                text_from_html = self.extract_plain_text_from_html(body_html)
                # NUEVO: Limpiar firmas empresariales
                body_plain = self.clean_email_body(text_from_html)
            else:
                body_plain = ""
            
            print(f"Body plain final: {len(body_plain)} caracteres")
            print(f"Preview: {body_plain[:200]}...")

            # 5. Extraer fecha del correo
            email_date = ''
            if message.get('receivedDateTime'):
                email_date = message.get('receivedDateTime')
            elif message.get('sentDateTime'):
                email_date = message.get('sentDateTime')
            elif message.get('createdDateTime'):
                email_date = message.get('createdDateTime')
            else:
                email_date = datetime.datetime.utcnow().isoformat() + 'Z'
           
            # 6. SEPARAR ATTACHMENTS E IMÁGENES
            print(f"\nPROCESANDO ATTACHMENTS")
            print(f"{'='*80}")
            print(f"Total de attachments recibidos: {len(attachments)}")
            
            processed_attachments = []
            binary_data = {}
            image_counter = 0
           
            for att in attachments:
                attachment_name = att.get('name', 'sin_nombre')
                attachment_type = att.get('contentType', 'application/octet-stream')
                attachment_size = att.get('size', 0)
                attachment_content = att.get('contentBytes', '') # <-- base64
               
                # *** Separar imágenes de otros archivos ***
                if attachment_type.startswith('image/'):
                   
                    # Agregar al diccionario con una clave única
                    key = f"image_{image_counter}"
                    binary_data[key] = {
                        'contentType': attachment_type,
                        'data': attachment_content,
                        'name': attachment_name,
                        'size': attachment_size
                    }
                    print(f"Agregado a binary_data['{key}']")
                    image_counter += 1
                else:
                    # Los demás archivos van a attachments
                    processed_attachments.append({
                        'name': attachment_name,
                        'contentType': attachment_type,
                        'size': attachment_size,
                        'contentBytes': attachment_content
                    })
                    print(f"Agregado a attachments[]")
            
            print(f"\nResultado de procesamiento:")
            print(f"Imágenes en binary: {image_counter}")
            print(f"Otros attachments: {len(processed_attachments)}")
            
            # 7. OBTENER EL .EML COMPLETO
            print(f"\nOBTENIENDO ARCHIVO .EML DEL EMAIL PRINCIPAL")
            eml_base64 = self.email_operations.get_email_as_base64(message_id)

            if eml_base64:
                print(f"Archivo .EML obtenido: {len(eml_base64)} caracteres (base64)")
            else:
                print("No se pudo obtener el archivo .EML")

            # 8. Extraer historial de conversación 
            print(f"\n{'='*80}")
            print("EXTRAYENDO HISTORIAL DE CONVERSACIÓN")
            print(f"{'='*80}")

            email_history = self.extract_nested_email_history(body_html, body_plain)
            
            if email_history:
                print(f"Historial de conversación encontrado: {len(email_history)} mensajes")
                for i, contenido in enumerate(email_history):
                    preview = contenido[:80] + "..." if len(contenido) > 80 else contenido
                    print(f"Mensaje {i+1}: {preview}")
            else:
                print("No se encontró historial de conversación (email único)")
           
            # *** FORMATO EXACTO ***

            print(f"\n{'='*100}")
            print("CONSTRUYENDO PAYLOAD FINAL")
            print(f"{'='*100}")

            email_data = {
                "json": {
                    "id": str(message_id),
                    "subject": message.get('subject', 'Sin asunto'),
                    "from": {
                        "value": [
                            {
                                "address": from_address
                            }
                        ]
                    },
                    "date": email_date,
                    "text": body_plain,
                    "textAsHtml": body_html,
                    "attachments": processed_attachments,
                    "email_history": email_history
                },
                "binary": binary_data
            }

            # *** AGREGAR EL .EML PRINCIPAL A LOS ATTACHMENTS ***
            if eml_base64:
                email_data["json"]["attachments"].append({
                    "name": f"{message_id}.eml",
                    "contentType": "message/rfc822",
                    "size": len(eml_base64),
                    "contentBytes": eml_base64
                })
                print("Archivo .eml agregado a attachments")
            else:
                print("ADVERTENCIA: No se pudo agregar el archivo .eml a attachments")
           
            # *** LOGGING COMPLETO DEL JSON FINAL ***
            print(f"\n" + "=" * 100)
            print("PAYLOAD COMPLETO - JSON FINAL:")
            print("=" * 100)
            print(json.dumps(email_data, indent = 2, ensure_ascii = False))
            print("=" * 100)

            return email_data
           
        except Exception as e:
            print(f"Error preparando datos para lambda destino: {str(e)}")
            return None
    
    def validate_payload_structure(self, email_data):
        """
        Valida que el payload tenga la estructura exacta esperada.
        """
        print(f"\n{'='*80}")
        print('VALIDANDO ESTRUCTURA DEL PAYLOAD')
        print(f"{'='*80}")

        errores = []

        try:
            # ========== VALIDACIÓN ESTRUCTURA PRINCIPAL ==========
            if 'json' not in email_data:
                errores.append("Falta la clave 'json'")
            
            if 'binary' not in email_data:
                errores.append("Falta la clave 'binary'")
            
            # ========== VALIDACIÓN JSON ==========
            json_data = email_data.get('json', {})
            
            campos_requeridos = ['id', 'subject', 'from', 'date', 'text', 'textAsHtml', 'attachments']
            for campo in campos_requeridos:
                if campo not in json_data:
                    errores.append(f"Falta el campo 'json.{campo}'")
            
            # Validar estructura específica del 'from'
            from_data = json_data.get('from', {})

            if 'value' not in from_data:
                errores.append("Falta 'json.from.value'")
            elif not isinstance(from_data['value'], list):
                errores.append("'json.from.value' debe ser un array")
            elif len(from_data['value']) > 0 and 'address' not in from_data['value'][0]:
                errores.append("Falta 'json.from.value[0].address'")
            
            # Validar tipos de datos
            if not isinstance(json_data.get('id', ''), str):
                errores.append("'json.id' debe ser string")

            if not isinstance(json_data.get('subject', ''), str):
                errores.append("'json.subject' debe ser string")
            
            if not isinstance(json_data.get('date', ''), str):
                errores.append("'json.date' debe ser string")
            
            if not isinstance(json_data.get('text', ''), str):
                errores.append("'json.text' debe ser string")
            
            if not isinstance(json_data.get('textAsHtml', ''), str):
                errores.append("'json.textAsHtml' debe ser string")
            
            if not isinstance(json_data.get('attachments', []), list):
                errores.append("'json.attachments' debe ser array")
            
            # ========== Validación email_history ==========
            if 'email_history' in json_data and not isinstance(json_data['email_history'], list):
                errores.append("'json.email_history' debe ser array")
            
            # ========== VALIDACIÓN BINARY (CLAVES DINÁMICAS) ==========
            binary_data = email_data.get('binary', {})

            if not isinstance(binary_data, dict):
                errores.append("'binary' debe ser un objeto")
            elif len(binary_data) > 0:
                print(f"binary es un diccionario con {len(binary_data)} claves")
                for key, img in binary_data.items():
                        if not key.startswith('image_'):
                            errores.append(f"Clave inesperada en binary: '{key}' (se espera formato 'image_N')")
                            continue
                        
                        # Extraer el número después de 'image_'
                        try:
                            int(key.split('_')[1])
                        except (IndexError, ValueError):
                            errores.append(f"Formato de clave inválido: '{key}' (debe ser 'image_0', 'image_1', etc.)")
                            continue
                        
                        # Validar que el valor sea un objeto
                        if not isinstance(img, dict):
                            errores.append(f"'binary.{key}' debe ser un objeto")
                            continue
                        
                        for field in ["contentType", "data", "name", "size"]:
                            if field not in img:
                                errores.append(f"Falta 'binary.{key}.{field}'")
                            elif field in ["contentType", "data", "name"] and not isinstance(img[field], str):
                                errores.append(f"'binary.{key}.{field}' debe ser string")
                            elif field == "size" and not isinstance(img[field], int):
                                errores.append(f"'binary.{key}.size' debe ser int")
            
            # ========== VALIDACIÓN ATTACHMENTS ==========
            attachments = json_data.get('attachments', [])
            for idx, att in enumerate(attachments):
                if not isinstance(att, dict):
                    errores.append(f"attachments[{idx}] debe ser un objeto")
                    continue
                
                for field in ['name', 'contentType', 'size', 'contentBytes']:
                    if field not in att:
                        errores.append(f"Falta 'attachments[{idx}].{field}'")
                    elif field in ['name', 'contentType', 'contentBytes'] and not isinstance(att[field], str):
                        errores.append(f"'attachments[{idx}].{field}' debe ser string")
                    elif field == 'size' and not isinstance(att[field], int):
                        errores.append(f"'attachments[{idx}].size' debe ser int")

            # ========== RESULTADO FINAL ==========
            print(f"{'='*80}")
            if errores:
                print(f'VALIDACION FALLIDA - {len(errores)} errores:')
                for i, error in enumerate(errores, 1):
                    print(f'  {i}. {error}')
                return False
            else:
                print(f'VALIDACION EXITOSA')
                print(f'  Attachments: {len(attachments)} | Imagenes: {len(binary_data)} | Historial: {len(json_data.get("email_history", []))}')
                return True
                
        except Exception as e:
            print(f'ERROR CRITICO: {str(e)}')
            import traceback
            print(traceback.format_exc())
            return False
    
    def send_to_destination_lambda(self, email_data, target_lambda_url):
        """
        Envía el email procesado a la función Lambda de destino.
        """
        print(f"\n{'='*80}")
        print('ENVIANDO A LAMBDA DESTINO')
        print(f"{'='*80}")

        # Validar estructura
        if not self.validate_payload_structure(email_data):
            print('El payload tiene errores de estructura')
            return False
        
        # Enviar al lambda destino
        try:
            print(f'Enviando a: {target_lambda_url}')

            # Verificar que el texto esté limpio antes de enviar
            text_preview = email_data['json']['text'][:600]
            print(f"Text preview a enviar: {text_preview}...")
            
            # Asegurar que el JSON esté bien formateado
            json_string = json.dumps(email_data, ensure_ascii = False)
            print(f"JSON string a enviar: {json_string[:700]}...") 
            
            # Verificar que el JSON sea válido
            try:
                json.loads(json_string)
            except json.JSONDecodeError as je:
                print(f"Error en formato JSON: {je}")
                return False
            
            response = requests.post(
                target_lambda_url,
                headers = {
                    'Content-Type': 'application/json; charset=utf-8'
                },
                json = email_data,  # requests automáticamente serializa a JSON
                timeout = 30
            )
            
            print(f"Status code: {response.status_code}")
            print(f"Response headers: {response.headers}")
            
            if response.status_code in [200, 201]:
                print('Enviado exitosamente al lambda destino')
                try:
                    result = response.json()
                    print(f'Respuesta: {result}')
                except:
                    print(f'Respuesta (texto): {response.text}')
                return True
            else:
                print(f'Error {response.status_code}: {response.text}')
                return False
                
        except requests.exceptions.RequestException as e:
            print(f'Error de request: {str(e)}')
            return False
        except Exception as e:
            print(f'Error enviando: {str(e)}')
            import traceback
            traceback.print_exc()
            return False