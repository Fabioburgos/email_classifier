# handler.py -> 'Manejador de solicitudes Lambda'

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent / "src"))

import os
import json
from src.classifier import classify_email 
from src.email_forwarder import hil_forwarder
from src.email_processor import email_processor

def lambda_handler(event, context):
    """
    Maneja las solicitudes entrantes a la función Lambda.
    """
    try:
        print("Lambda iniciado")
        print(f"HTTP Method: {event.get('httpMethod', 'Unknown')}")
        print(f"Path: {event.get('path', 'Unknown')}")

        # Microsoft Graph validation: Si hay validationToken en query params
        query_params = event.get("queryStringParameters") or {}
        validation_token = query_params.get("validationToken")

        if validation_token:
            print(f"Validación de webhook recibida: {validation_token}")

            return {
                "statusCode": 200,
                "headers": {
                    "content-type": "text/plain"
                },
                "body": validation_token
            }
        
        # Detectar paths
        path = (
            event.get('rawPath') or 
            event.get('path') or
            event.get('requestContext', {}).get('http', {}).get('path', '')
        ).lower()

        http_method = (
            event.get('requestContext', {}).get('http', {}).get('method') or 
            event.get('httpMethod', '')
        ).upper()

        # Inicializar HIL FORWARDER
        if hil_forwarder is None:
            return {
                "statusCode": 500,
                "headers": {
                    "Content-Type": "application/json"
                },
                "body": json.dumps(
                    {
                        "error": "Error al inicializar el HIL FORWARDER"
                    }
                )
            }
        
        # Endpoint para mover emails a HIL
        if '/move-to-hil' in path and http_method == 'POST':
            print("Endpoint move-to-hil detectado")

            if not event.get("body"):
                return {
                    "statusCode": 400,
                    "headers": {
                        "Content-Type": "application/json"
                    },
                    "body": json.dumps(
                        {
                            "error": "El cuerpo de la solicitud está vacío"
                        }
                    )
                }
            
            try:
                body = json.loads(event["body"])
            except json.JSONDecodeError:
                return {
                    "statusCode": 400,
                    "headers": {
                        "Content-Type": "application/json"
                    },
                    "body": json.dumps(
                        {
                            "error": "El cuerpo de la solicitud no es un JSON válido"
                        }
                    )
                }
            
            # Procesar solicitud de mover a HIL
            try:
                result = email_processor.process_hil_move_request_enhanced(body)

                if result['success']:
                    return {
                        "statusCode": 200,
                        "headers": {
                            "Content-Type": "application/json"
                        },
                        "body": json.dumps(
                            {
                                "status": "success",
                                "message": "Emails procesados para mover a HIL",
                                "data": result['summary']
                            }
                        )
                    }
                else:
                    return {
                        "statusCode": 400,
                        "headers": {
                            "Content-Type": "application/json"
                        },
                        "body": json.dumps(
                            {
                                "status": "error",
                                "error": result['error']
                            }
                        )
                    }
                
            except Exception as e:
                print(f"Error procesando move-to-hil: {str(e)}")
                return {
                    "statusCode": 500,
                    "headers": {
                        "Content-Type": "application/json"
                    },
                    "body": json.dumps(
                        {
                            "status": "error",
                            "error": str(e)
                        }
                    )
                }
        
        # Si no hay body y no es move-to-hil, error
        if not event.get("body"):
            print("No hay body en la petición")
            return {
                "statusCode": 400,
                "headers": {
                    "Content-Type": "application/json"
                },
                "body": json.dumps(
                    {
                        "error": "El cuerpo de la solicitud está vacío"
                    }
                )
            }
        
        # Intentar parsear el body
        try:
            body = json.loads(event["body"])
        except json.JSONDecodeError:
            print("JSON inválido en body")
            return {
                "statusCode": 400,
                "headers": {
                    "Content-Type": "application/json"
                },
                "body": json.dumps(
                    {
                        "error": "El cuerpo de la solicitud no es un JSON válido"
                    }
                )
            }
        
        # Detección de notificaciones de Microsoft Graph API
        if "value" in body and isinstance(body.get("value"), list):
            print("Notificaciones de Microsoft Graph detectadas")

            # Procesar las notificaciones automáticamente
            notifications = body["value"]

            # Separar notificaciones: Inbox vs HIL
            inbox_notifications = []
            hil_notifications = []

            # Inicializar HIL FORWARDER si hay notificaciones
            hil_forwarder_initialized = hil_forwarder is not None

            # Clasificar notificaciones
            for notification in notifications:
                if notification.get("clientState") == "orchestrator-invoked":
                    notification["changeType"] = "created"
                    print("MODIFICACIÓN MCP: changeType 'created' inyectado debido a 'orchestrator-invoked'.")
                if hil_forwarder_initialized:

                    if hil_forwarder.detect_hil_notification(notification):
                        hil_notifications.append(notification)
                        print(f'Notificación HIL detectada')
                    else:
                        inbox_notifications.append(notification)
                        print(f'Notificación de Inbox detectada')
                else:
                    inbox_notifications.append(notification)

            print(f'Notificaciones INBOX: {len(inbox_notifications)}')
            print(f'Notificaciones HIL: {len(hil_notifications)}')

            # Resultados combinados
            results_combined = {
                "inbox_processing": {"procesadas": 0, "exitosas": 0, "fallidas": 0},
                "hil_processing": {"procesadas": 0, "emails_reenviados": 0, "errores": 0},
                "total_notifications": len(notifications)
            }

            # Procesar notificaciones Inbox
            if inbox_notifications:
                print(f'Procesando {len(inbox_notifications)} notificaciones INBOX...')
                target_lambda_url = os.environ.get('TARGET_LAMBDA_URL')

                inbox_result = email_processor.process_notifications(inbox_notifications, target_lambda_url)
                results_combined["inbox_processing"] = {
                    "procesadas": inbox_result["procesadas"],
                    "exitosas": inbox_result["exitosas"],
                    "fallidas": inbox_result["fallidas"],
                    "detalles": inbox_result["detalles"]
                }

            # DESHABILITADO: Procesamiento de notificaciones HIL (reenvío a correo destino)
            # Los emails ahora solo se MUEVEN a HIL, pero NO se reenvían
            if hil_notifications and hil_forwarder_initialized:
                print(f'\n{"="*80}')
                print(f'NOTIFICACIONES HIL DETECTADAS: {len(hil_notifications)}')
                print(f'{"="*80}')
                print('PROCESAMIENTO HIL DESHABILITADO')
                print('Los emails en HIL NO serán reenviados a correo destino')
                print('Solo permanecerán en la carpeta HIL')
                print(f'{"="*80}\n')

                # NO procesar, solo registrar
                results_combined["hil_processing"] = {
                    "procesadas": len(hil_notifications),
                    "emails_reenviados": 0,
                    "errores": 0,
                    "detalles": ["HIL forwarding deshabilitado - emails solo movidos a carpeta"]
                }

                # CÓDIGO ORIGINAL DESHABILITADO:
                # hil_result = hil_forwarder.process_hil_notifications_batch(hil_notifications)
                # results_combined["hil_processing"] = {
                #     "procesadas": hil_result.get("total_notificaciones", 0),
                #     "emails_reenviados": hil_result.get("emails_reenviados", 0),
                #     "errores": hil_result.get("errores", 0),
                #     "detalles": hil_result.get("detalles", [])
                # }
            
            print("=== RESUMEN FINAL COMBINADO ===")
            print(f"Total notificaciones: {results_combined['total_notifications']}")
            print(f"INBOX - Procesadas: {results_combined['inbox_processing']['procesadas']}, Exitosas: {results_combined['inbox_processing']['exitosas']}")
            print(f"HIL - Procesadas: {results_combined['hil_processing']['procesadas']}, Reenviadas: {results_combined['hil_processing']['emails_reenviados']}")

            return {
                "statusCode": 200,
                "headers": {
                    "Content-Type": "application/json"
                },
                "body": json.dumps(
                    {
                        "status": "notifications_processed_successfully",
                    "summary": results_combined,
                    "message": f"Procesadas {results_combined['total_notifications']} notificaciones (INBOX: {len(inbox_notifications)}, HIL: {len(hil_notifications)})"
                    }
                )
            }

        # Si no es notificación de Graph, procesar como clasificación directa
        email_body = body.get("email_body", "")

        if not email_body:
            print("email_body requerido para clasificación directa")
            return {
                "statusCode": 400,
                "headers": {
                    "Content-Type": "application/json"
                },
                "body": json.dumps(
                    {
                        "error": "email_body is required"
                    }
                )
            }
        
        print("Procesando clasificación directa")
        classification = classify_email(email_body)
        print(f"Clasificación: {classification}")

        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps(
                {
                    "classification": classification
                }
            )
        }
    
    except Exception as e:
        print(f"Error general en lambda_handler: {str(e)}")
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps(
                {
                    "error": str(e)
                }
            )
        }