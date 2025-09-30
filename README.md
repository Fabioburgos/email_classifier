# Sistema de Clasificación de Correos con AWS Lambda

Este proyecto consiste en un clasificador de correos electrónicos que funciona en AWS Lambda. Cuando llega un nuevo mensaje, el sistema analiza, procesa y clasifica los correos, enviando los resultados a un endpoint. Además, gestiona las carpetas de correos en la bandeja de entrada.

## Getting Started

### Instalación
1. Clona este repositorio.
2. Asegúrate de tener configuradas las credenciales de AWS para acceder a los recursos necesarios.
3. Implementa las funciones Lambda usando el código proporcionado en `src/email_processor.py`.

### Dependencias
- AWS SDK para Python (boto3)
- Bibliotecas comuns como pandas (usadas en `utils/email_normalizer.py`)
- Otros paquetes requeridos se especifican en tu entorno de desarrollo (por ejemplo, `requirements.txt` si está disponible).

### Recomendaciones
- Configura las variables de entorno y permisos necesarios para que las funciones Lambda puedan acceder a los servicios de AWS.

## Build and Test
- Para desplegar, crea una función Lambda en AWS utilizando el código en `src/`.
- Para probar localmente, simula eventos de Lambda con datos de ejemplo de correos.

## Funcionalidades principales
- Análisis de la estructura del email (`classifier.py`)
- Normalización y limpieza del contenido del email (`email_normalizer.py`)
- Detección del cliente de correo (Outlook, Gmail, Apple Mail, Thunderbird, etc.) (`email_conversation_parser.py`)
- Gestión de carpetas de correos (crear, buscar, obtener) (`email_processor.py`)
- Procesamiento completo del email, incluyendo extracción de contenido y envío a endpoint (`email_processor.py`)