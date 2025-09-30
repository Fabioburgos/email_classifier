# src/modules/email_processing.py -> 'Procesamiento y transformación de emails'

import re
import json
import datetime
import requests
from .email_operations import EmailOperations
from utils.email_conversation_parser import extract_email_history


class EmailProcessing:
    def __init__(self):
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
                print(f"   De: {msg.get('from', 'Desconocido')}")
                
                # ARREGLAR el error del subject - usar get con valor por defecto y validar
                subject = msg.get('subject') or 'Sin asunto'
                subject_preview = subject[:50] + "..." if len(subject) > 50 else subject
                print(f"   Asunto: {subject_preview}")
                
                print(f"   Cliente: {msg.get('client_type', 'Unknown')}")
                
                # ARREGLAR el error del content - usar get con valor por defecto y validar
                content = msg.get('content') or ''
                content_preview = content[:100] + "..." if len(content) > 100 else content
                print(f"   Contenido: {content_preview}")
                
                print(f"   Headers detectados: {msg.get('has_headers', False)}")
                print(f"   Secuencia: {msg.get('sequence', i)}")
            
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
           
            # 4. bodyPlain: usar el MISMO texto que se envía al clasificador
            body_plain = body_for_classifier
           
            # Si no tenemos el body del clasificador, extraerlo del HTML
            if not body_plain and body_html:
                body_plain = self.extract_plain_text_from_html(body_html)
           
            # 5. Extraer fecha del correo
            email_date = ''
            if message.get('receivedDateTime'):
                email_date = message.get('receivedDateTime')
            elif message.get('sentDateTime'):
                email_date = message.get('sentDateTime')
            elif message.get('createdDateTime'):
                email_date = message.get('createdDateTime')
            else:
                email_date = datetime.utcnow().isoformat() + 'Z'
           
            # *** SEPARAR ATTACHMENTS E IMÁGENES ***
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
                    image_counter += 1
                else:
                    # Los demás archivos van a attachments
                    processed_attachments.append({
                        'name': attachment_name,
                        'contentType': attachment_type,
                        'size': attachment_size,
                        'contentBytes': attachment_content
                    })
            
            # 6. OBTENER EL .EML COMPLETO DEL EMAIL PRINCIPAL 
            eml_base64 = self.email_operations.get_email_as_base64(message_id)

            # 7. Extraer historial de conversación 
            print("Extrayendo historial con parser robusto...")
            email_history = self.extract_nested_email_history(body_html, body_plain)
            
            if email_history:
                print(f"Historial de conversación encontrado: {len(email_history)} mensajes")
                for i, contenido in enumerate(email_history):
                    preview = contenido[:50] + "..." if len(contenido) > 50 else contenido
                    print(f"  Mensaje {i+1}: {preview}")
            else:
                print("No se encontró historial de conversación")
           
            # *** FORMATO EXACTO ***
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
                    "email_history": email_history  # ← NUEVO CAMPO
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
        print('Validando estructura del payload...')
        errores = []

        try:
            # Validar estructura principal
            if 'json' not in email_data:
                errores.append("Falta la clave 'json'")
            
            if 'binary' not in email_data:
                errores.append("Falta la clave 'binary'")
            
            # Validar estructura del json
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
            
            # Validar estructura del binary (image es OPCIONAL)
            binary_data = email_data.get('binary', {})
            if not isinstance(binary_data, dict):
                errores.append("'binary' debe ser un objeto")
            else:
                # Solo validar 'image' SI EXISTE en binary
                if "image" in binary_data:
                    if not isinstance(binary_data["image"], list):
                        errores.append("'binary.image' debe ser un array")
                    else:
                        for idx, img in enumerate(binary_data["image"]):
                            if not isinstance(img, dict):
                                errores.append(f"'binary.image[{idx}]' debe ser un objeto")
                                continue
                            for key in ["contentType", "data", "name", "size"]:
                                if key not in img:
                                    errores.append(f"Falta 'binary.image[{idx}].{key}'")
                                else:
                                    # Validación de tipos
                                    if key in ["contentType", "data", "name"] and not isinstance(img[key], str):
                                        errores.append(f"'binary.image[{idx}].{key}' debe ser string")
                                    if key == "size" and not isinstance(img[key], int):
                                        errores.append(f"'binary.image[{idx}].size' debe ser int")
            
            if errores:
                print('Errores encontrados en la estructura:')
                for error in errores:
                    print(f'   - {error}')
                return False
            else:
                print('Estructura del payload es correcta')
                return True
                
        except Exception as e:
            print(f'Error validando estructura: {str(e)}')
            return False
    
    def send_to_destination_lambda(self, email_data, target_lambda_url):
        """
        Envía el email procesado a la función Lambda de destino.
        """
        print('Preparando envío a lambda destino...')

        # Validar estructura
        if not self.validate_payload_structure(email_data):
            print('El payload tiene errores de estructura')
            return False
        
        # Enviar al lambda destino
        try:
            print(f'Enviando a: {target_lambda_url}')
            
            # Asegurar que el JSON esté bien formateado
            import json
            json_string = json.dumps(email_data, ensure_ascii = False)
            print(f"JSON string a enviar: {json_string[:500]}...") 
            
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