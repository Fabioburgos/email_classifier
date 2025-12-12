# src/email_forwarder.py -> 'Reenvío de correos electrónicos HIL'

import os
import json
import time
import hashlib
import datetime
import requests
from src.modules.graph_client import GraphClient
from src.modules.email_search import EmailSearch
from src.modules.folder_manager import FolderManager

class HILEmailForwarder:
    def __init__(self, subscription_id=None):
        """
        Inicializa HILEmailForwarder con inyección de dependencias.

        Args:
            subscription_id (str, optional): ID de suscripción para obtener credenciales
                                            de DynamoDB (multi-tenant).
                                            Si no se proporciona, usa variables de entorno (legacy).
        """
        # Inicializar GraphClient con subscription_id
        self.graph_client = GraphClient(subscription_id=subscription_id)

        # Inyectar GraphClient en módulos dependientes
        self.folder_manager = FolderManager(self.graph_client)
        self.email_search = EmailSearch(self.graph_client, self.folder_manager)

        # Configuración desde variables de entorno 
        self.forward_to_email = os.environ.get('HIL_FORWARD_TO_EMAIL')
        self.hil_client_state = os.environ.get('HIL_CLIENT_STATE', 'HILSecretState456')

        # Configuración para prevenir bucles infinitos
        self.max_retry_attempts = int(os.environ.get('HIL_MAX_RETRIES', '3'))
        self.retry_delay_seconds = int(os.environ.get('HIL_RETRY_DELAY', '5'))

        if not self.forward_to_email:
            raise ValueError("HIL_FORWARD_TO_EMAIL debe estar configurado en las variables de entorno")
    
    def detect_hil_notification(self, notification):
        """
        Detecta si una notificación es del tipo HIL.
        """
        try:
            # Método 1: Verificar clientState
            client_state = notification.get('clientState', '')
            if client_state == self.hil_client_state:
                print(f'Notificación HIL detectada por clientState: {client_state}')
                return True
            
            # Método 2: Verificar si el recurso contiene referencia a HIL
            resource = notification.get('resource', '').upper()
            if 'HIL' in resource:
                print(f'Notificación HIL detectada por resource: {resource}')
                return True
            
            # Método 3: Verificar si el messageId está en carpeta HIL - MEJORADO
            message_id = self.extract_message_id_from_notification(notification)
            if message_id:
                # Usar el nuevo método mejorado para verificar ubicación
                is_in_hil = self.verify_message_in_hil(message_id)
                if is_in_hil:
                    print('Notificación HIL detectada por verificación de ubicación mejorada')
                    return True

            return False
            
        except Exception as e:
            print(f'Error detectando notificación HIL: {str(e)}')
            return False
    
    def verify_message_in_hil(self, message_id):
        """
        Verifica si el mensaje con message_id está en la carpeta HIL.
        """
        try:
            print(f'Verificando si mensaje {message_id} está en HIL...')
            
            # Obtener ID de carpeta HIL
            hil_folder_id = self.folder_manager.get_or_create_hil_folder()
            if not hil_folder_id:
                print('No se pudo obtener ID de carpeta HIL')
                return False
            
            # Obtener información del mensaje
            message_info = self.email_search.validate_message_exists_enhanced(message_id)
            if not message_info:
                print(f'Mensaje {message_id} no encontrado')
                return False
            
            # Verificar si el parentFolderId coincide con HIL
            current_folder_id = message_info.get('current_folder_id', '')
            
            if current_folder_id == hil_folder_id:
                print(f'Mensaje está en carpeta HIL (ID: {hil_folder_id})')
                return True
            else:
                print(f'Mensaje NO está en HIL. Está en carpeta: {current_folder_id}')
                return False
                
        except Exception as e:
            print(f'Error verificando mensaje en HIL: {str(e)}')
            return False
    
    def extract_message_id_from_notification(self, notification):
        """
        Extrae el messageId de una notificación.
        """
        try:
            resource = notification.get('resource', '')
            
            # Método 1: Formato estándar
            if '/messages/' in resource:
                return resource.split('/messages/')[-1]
            
            # Método 2: Formato alternativo
            elif '/Messages/' in resource:
                return resource.split('/Messages/')[-1]
            
            # Método 3: ResourceData
            elif 'resourceData' in notification:
                resource_data = notification.get('resourceData', {})
                return resource_data.get('id') or resource_data.get('Id')
            
            return None
            
        except Exception as e:
            print(f'Error extrayendo message_id: {str(e)}')
            return None
        
    def generate_processing_key(self, message_id):
        """
        Genera una clave única para rastrear el procesamiento de un mensaje.
        """
        # Usar hash del message_id + timestamp del día para generar clave única
        fecha_hoy = datetime.utcnow().strftime('%Y-%m-%d')
        clave_base = f"{message_id}_{fecha_hoy}"
        return hashlib.md5(clave_base.encode()).hexdigest()[:16]

    def mark_as_processed(self, message_id, status = 'processing'):
        """
        Marca un mensaje como procesado usando una clave única.
        """
        try:
            clave = self.generate_processing_key(message_id)
            timestamp = datetime.utcnow().isoformat()
            
            # Log detallado para tracking
            print(f'MARCANDO COMO {status.upper()}: {message_id}')
            print(f'Clave de tracking: {clave}')
            print(f'Timestamp: {timestamp}')
            print(f'Status: {status}')
            
            return clave
            
        except Exception as e:
            print(f'Error marcando como procesado: {str(e)}')
            return None
    
    def already_recently_processed(self, message_id):
        """
        Verifica si un mensaje ya fue procesado recientemente.
        """
        try:
            message_info = self.email_search.validate_message_exists_enhanced(message_id)
            if not message_info:
                return False
            
            subject = message_info.get('subject', '')
            
            # Verificar si el subject ya indica que fue reenviado
            if 'FWD:' in subject.upper() and 'HIL' in subject.upper():
                print(f'Email ya parece haber sido procesado (subject: {subject})')
                return True
            
            # Verificar si el subject contiene nuestra marca específica
            if '[HIL-REENVIADO]' in subject.upper():
                print(f'Email ya tiene marca de reenvío HIL')
                return True
                
            return False
            
        except Exception as e:
            print(f'Error verificando si fue procesado: {str(e)}')
            return False
    
    def resend_full_email(self, message_id):
        """
        Reenvía el email completo a la dirección configurada.
        """
        try:
            print(f'=== REENVÍO CON PROTECCIÓN ANTI-BUCLES: {message_id} ===')
            
            # 1. Verificar si ya fue procesado recientemente
            if self.already_recently_processed(message_id):
                print('Email ya fue procesado recientemente - SALTANDO')
                return {
                    'success': True,
                    'message': 'Email ya fue procesado anteriormente',
                    'message_id': message_id,
                    'action': 'skipped_already_processed'
                }
            
            # 2. Marcar como "en proceso" para evitar procesamientos paralelos
            clave_tracking = self.mark_as_processed(message_id, 'processing')
            
            # 3. Validar que el mensaje existe y está en HIL
            if not self.verify_message_in_hil(message_id):
                print(f'Email no está en carpeta HIL - CANCELANDO reenvío')
                return {
                    'success': False,
                    'error': 'Email no está en carpeta HIL',
                    'message_id': message_id,
                    'action': 'cancelled_not_in_hil'
                }
            
            # 4. Obtener datos completos del mensaje
            message_info = self.email_search.validate_message_exists_enhanced(message_id)
            if not message_info:
                return {
                    'success': False,
                    'error': 'Email no encontrado con búsqueda mejorada',
                    'message_id': message_id
                }
            
            message_data = message_info['data']
            
            # 5. Preparar datos del reenvío
            subject = message_data.get('subject', 'Sin asunto')
            original_sender = 'Desconocido'
            if message_data.get('from') and message_data['from'].get('emailAddress'):
                original_sender = message_data['from']['emailAddress'].get('address', 'Desconocido')
            
            # 6. SISTEMA DE REINTENTOS para el envío
            max_attempts = self.max_retry_attempts
            for attempt in range(1, max_attempts + 1):
                print(f'Intento de envío {attempt}/{max_attempts}')
                
                try:
                    resultado_envio = self.perform_send_with_validation(
                        message_data, 
                        message_id, 
                        original_sender,
                        clave_tracking,
                        attempt
                    )
                    
                    if resultado_envio['success']:
                        # Marcar como enviado exitosamente
                        self.mark_as_processed(message_id, 'sent_successfully')
                        
                        print(f'Email reenviado exitosamente en intento {attempt}')
                        return resultado_envio
                    else:
                        print(f'Intento {attempt} falló: {resultado_envio.get("error", "Error desconocido")}')
                        
                        # Si no es el último intento, esperar antes de reintentar
                        if attempt < max_attempts:
                            print(f'Esperando {self.retry_delay_seconds} segundos antes del siguiente intento...')
                            time.sleep(self.retry_delay_seconds)
                        
                except Exception as e:
                    print(f'Excepción en intento {attempt}: {str(e)}')
                    if attempt < max_attempts:
                        time.sleep(self.retry_delay_seconds)
            
            # Si llegamos aquí, todos los intentos fallaron
            self.mark_as_processed(message_id, 'failed_all_attempts')
            
            return {
                'success': False,
                'error': f'Falló después de {max_attempts} intentos',
                'message_id': message_id,
                'action': 'failed_max_retries',
                'attempts_made': max_attempts
            }
                
        except Exception as e:
            error_msg = f'Error crítico en reenvío: {str(e)}'
            print(f'{error_msg}')
            self.mark_as_processed(message_id, 'error_critical')
            return {
                'success': False,
                'error': error_msg,
                'message_id': message_id,
                'action': 'critical_error'
            }
    
    def perform_send_with_validation(self, message_data, message_id, original_sender, clave_tracking, attempt_number):
        """
        Realiza el envío del mensaje con validación.
        """
        try:
            print(f'Realizando envío (intento {attempt_number})...')
            
            # Preparar el mensaje con marca anti-bucle
            subject = message_data.get('subject', 'Sin asunto')
            original_body = message_data.get('body', {}).get('content', '')
            original_date = message_data.get('receivedDateTime', '')
            
            # Crear subject con marca única para evitar bucles
            forward_subject = f"[HIL-REENVIADO] FWD: {subject} [Tracking: {clave_tracking}]"
            
            # Crear contenido del reenvío
            forward_body = self.create_improved_resend_content(
                original_sender, 
                original_date, 
                subject, 
                original_body,
                clave_tracking,
                attempt_number
            )
            
            # Obtener attachments
            attachments_data = []
            try:
                attachments_response = self.graph_client.make_graph_request(
                    f'/users/{self.graph_client.target_user_email}/messages/{message_id}/attachments'
                )
                if attachments_response and 'value' in attachments_response:
                    attachments_data = attachments_response['value']
            except Exception as e:
                print(f'Error obteniendo attachments: {str(e)}')
            
            # Preparar attachments para reenvío
            forward_attachments = []
            if attachments_data:
                forward_attachments = self.prepare_attachments_for_resend(attachments_data)
            
            # Crear mensaje de reenvío con validación mejorada
            forward_message_data = {
                "message": {
                    "subject": forward_subject,
                    "body": {
                        "contentType": "HTML",
                        "content": forward_body
                    },
                    "toRecipients": [
                        {
                            "emailAddress": {
                                "address": self.forward_to_email,
                                "name": "Destinatario HIL"
                            }
                        }
                    ],
                    "attachments": forward_attachments
                }
            }
            
            print(f'Enviando a: {self.forward_to_email}')
            print(f'Subject: {forward_subject}')
            print(f'Attachments: {len(forward_attachments)}')
            print(f'Tamaño del body: {len(forward_body)} chars')
            
            # ENVÍO CON VALIDACIÓN MEJORADA
            url = f'https://graph.microsoft.com/v1.0/users/{self.graph_client.target_user_email}/sendMail'
            headers = {
                'Authorization': f'Bearer {self.graph_client._access_token}',
                'Content-Type': 'application/json'
            }
            
            response = requests.post(
                url, 
                headers = headers, 
                json = forward_message_data, 
                timeout = 30
            )
            
            print(f'Response status: {response.status_code}')
            print(f'Response headers: {dict(response.headers)}')
            
            if response.status_code == 202:  # Accepted - email enviado
                print('Email enviado exitosamente (202 Accepted)')
                
                return {
                    'success': True,
                    'message': 'Email reenviado exitosamente',
                    'message_id': message_id,
                    'forward_to': self.forward_to_email,
                    'subject': forward_subject,
                    'original_sender': original_sender,
                    'attachments_count': len(forward_attachments),
                    'attempt_number': attempt_number,
                    'tracking_key': clave_tracking,
                    'response_status': response.status_code
                }
            else:
                error_detail = f'HTTP {response.status_code}: {response.text}'
                print(f'Error en envío: {error_detail}')
                
                return {
                    'success': False,
                    'error': error_detail,
                    'message_id': message_id,
                    'attempt_number': attempt_number,
                    'response_status': response.status_code
                }
                
        except requests.exceptions.Timeout:
            return {
                'success': False,
                'error': 'Timeout enviando email',
                'message_id': message_id,
                'attempt_number': attempt_number
            }
        except requests.exceptions.RequestException as e:
            return {
                'success': False,
                'error': f'Error de conexión: {str(e)}',
                'message_id': message_id,
                'attempt_number': attempt_number
            }
        except Exception as e:
            return {
                'success': False,
                'error': f'Error inesperado: {str(e)}',
                'message_id': message_id,
                'attempt_number': attempt_number
            }
    
    def create_improved_resend_content(self, original_sender, original_date, original_subject, original_body, tracking_key, attempt_number):
        """
        Crea el contenido HTML para el reenvío del email con formato mejorado.
        """
        try:
            # Formatear fecha si es posible
            date_formatted = original_date
            if original_date:
                try:
                    date_obj = datetime.fromisoformat(original_date.replace('Z', '+00:00'))
                    date_formatted = date_obj.strftime('%d/%m/%Y a las %H:%M')
                except:
                    pass
            
            # Timestamp actual
            now_formatted = datetime.utcnow().strftime('%d/%m/%Y %H:%M:%S UTC')
            
            # Plantilla HTML del reenvío con tracking
            forward_content = f"""
            <div style="font-family: Arial, sans-serif;">
                <div style="border-left: 4px solid #0078d4; padding-left: 15px; margin-bottom: 20px; background-color: #f8f9fa; padding: 15px;">
                    <h3 style="color: #0078d4; margin: 0 0 10px 0;">Email Reenviado desde HIL</h3>
                    <p style="margin: 5px 0;"><strong>De:</strong> {original_sender}</p>
                    <p style="margin: 5px 0;"><strong>Fecha original:</strong> {date_formatted}</p>
                    <p style="margin: 5px 0;"><strong>Asunto original:</strong> {original_subject}</p>
                    <p style="margin: 5px 0;"><strong>Reenviado:</strong> {now_formatted}</p>
                    <p style="margin: 5px 0; color: #666;"><em>Este email fue detectado en la carpeta HIL y reenviado automáticamente.</em></p>
                    
                    <div style="margin-top: 10px; padding: 8px; background-color: #e8f4ff; border-radius: 4px; font-size: 12px; color: #666;">
                        <strong>Información de tracking:</strong><br>
                        Clave: {tracking_key} | Intento: {attempt_number} | Sistema: HIL Auto-Forward v2.0
                    </div>
                </div>
                
                <div style="border-top: 2px solid #e1e5e9; padding-top: 15px;">
                    <h4 style="color: #333;">Contenido Original:</h4>
                    <div style="border-left: 2px solid #ddd; padding-left: 10px;">
                        {original_body}
                    </div>
                </div>
            </div>
            """
            
            return forward_content
            
        except Exception as e:
            print(f'Error creando contenido de reenvío mejorado: {str(e)}')
            return f"<p>Error procesando contenido original: {str(e)}</p><br>{original_body}"
        
    def prepare_attachments_for_resend(self, attachments_data):
        """
        Prepara los attachments para el reenvío.
        """
        try:
            forward_attachments = []
            
            for att in attachments_data:
                attachment_name = att.get('name', 'sin_nombre')
                attachment_type = att.get('contentType', 'application/octet-stream')
                attachment_size = att.get('size', 0)
                attachment_content = att.get('contentBytes', '')
                
                # Validar que el attachment tiene contenido
                if not attachment_content:
                    print(f'Attachment sin contenido: {attachment_name}')
                    continue
                
                # Validar tamaño (max 25MB para Graph API)
                if attachment_size > 25 * 1024 * 1024:  # 25MB
                    print(f'Attachment muy grande, saltando: {attachment_name} ({attachment_size} bytes)')
                    continue
                
                # Graph API format para attachments en sendMail
                forward_attachment = {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": attachment_name,
                    "contentType": attachment_type,
                    "contentBytes": attachment_content
                }
                
                forward_attachments.append(forward_attachment)
                print(f'Attachment preparado: {attachment_name} ({attachment_size} bytes)')
            
            return forward_attachments
            
        except Exception as e:
            print(f'Error preparando attachments: {str(e)}')
            return []
    
    def process_hil_notification(self, notification):
        """
        Procesa una notificación HIL para reenviar el email.
        """
        try:
            print(f'=== PROCESANDO NOTIFICACIÓN HIL (V2.0) ===')
            print(f'Notificación: {json.dumps(notification, indent = 2)}')
            
            # 1. Verificar que es una notificación HIL
            if not self.detect_hil_notification(notification):
                return {
                    'success': False,
                    'error': 'La notificación no es de la carpeta HIL',
                    'action': 'ignored'
                }
            
            # 2. Extraer message_id
            message_id = self.extract_message_id_from_notification(notification)
            if not message_id:
                return {
                    'success': False,
                    'error': 'No se pudo extraer message_id de la notificación HIL'
                }
            
            print(f'Procesando email HIL: {message_id}')
            
            # 3. Verificar si ya fue procesado (protección adicional)
            if self.already_recently_processed(message_id):
                print(f'Email ya procesado recientemente - SALTANDO')
                return {
                    'success': True,
                    'action': 'skipped',
                    'message_id': message_id,
                    'reason': 'already_processed_recently'
                }
            
            # 4. Esperar a que el email esté completamente disponible
            print('Esperando disponibilidad completa del email...')
            time.sleep(3)
            
            # 5. Reenviar el email completo con sistema de reintentos
            resultado = self.resend_full_email(message_id)
            
            if resultado['success']:
                print(f'Email HIL reenviado exitosamente')
                return {
                    'success': True,
                    'action': 'forwarded',
                    'message_id': message_id,
                    'forward_details': resultado
                }
            else:
                print(f'❌ Error reenviando email HIL: {resultado["error"]}')
                return {
                    'success': False,
                    'action': 'forward_failed',
                    'message_id': message_id,
                    'error': resultado['error']
                }
                
        except Exception as e:
            error_msg = f'Error procesando notificación HIL: {str(e)}'
            print(f'{error_msg}')
            return {
                'success': False,
                'error': error_msg,
                'action': 'processing_exception'
            }
    
    def process_hil_notifications_batch(self, notifications):
        """
        Procesa un lote de notificaciones HIL.
        """
        try:
            print(f'=== PROCESANDO LOTE DE NOTIFICACIONES HIL (V2.0) ===')
            print(f'Total notificaciones: {len(notifications)}')
            
            results = {
                "total_notificaciones": len(notifications),
                "hil_notifications": 0,
                "emails_reenviados": 0,
                "emails_saltados": 0,
                "errores": 0,
                "detalles": []
            }
            
            for i, notification in enumerate(notifications, 1):
                print(f'\n--- Notificación {i}/{len(notifications)} ---')
                
                # Procesar cada notificación
                resultado = self.process_hil_notification(notification)
                
                # Contar estadísticas
                if self.detect_hil_notification(notification):
                    results["hil_notifications"] += 1
                
                if resultado['success']:
                    action = resultado.get('action', '')
                    if action == 'forwarded':
                        results["emails_reenviados"] += 1
                    elif action == 'skipped':
                        results["emails_saltados"] += 1
                else:
                    results["errores"] += 1
                
                results["detalles"].append({
                    "notificacion_index": i,
                    "resultado": resultado
                })
            
            print(f'\n=== RESUMEN PROCESAMIENTO HIL (V2.0) ===')
            print(f'Total notificaciones: {results["total_notificaciones"]}')
            print(f'Notificaciones HIL: {results["hil_notifications"]}')
            print(f'Emails reenviados: {results["emails_reenviados"]}')
            print(f'Emails saltados (ya procesados): {results["emails_saltados"]}')
            print(f'Errores: {results["errores"]}')
            
            return results

        except Exception as e:
            print(f'Error procesando lote HIL: {str(e)}')
            return {
                "total_notificaciones": len(notifications),
                "error": str(e)
            }

# NOTA: Instancia global eliminada para soporte multi-tenant
# Ahora se crea dinámicamente en handler.py con subscription_id por request