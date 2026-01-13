
# Documentación del Proyecto: Clasificador de Correos Empresariales

## 1. Propósito y Funcionalidad

### Propósito General
El proyecto es un sistema diseñado para **analizar, clasificar y gestionar correos electrónicos empresariales** de manera automática. Su objetivo principal es procesar las solicitudes recibidas por correo, clasificarlas en categorías predefinidas y, en base a esa clasificación, ejecutar acciones específicas como mover el correo a una carpeta designada o reenviarlo.

El sistema está construido para operar en un entorno **serverless** utilizando **AWS Lambda**, lo que le permite escalar de manera eficiente y procesar correos en tiempo real a medida que llegan.

### Funcionalidades Clave

- **Clasificación de Correos con IA**:
  - Utiliza el modelo **GPT-4o-mini de Azure OpenAI** para analizar el contenido de los correos.
  - Clasifica los correos en categorías como `ALTA/BAJA` (para solicitudes de gestión de usuarios, accesos o soporte técnico) o `NO CLASIFICABLE` (para consultas, notificaciones o solicitudes ambiguas).
  - El prompt de clasificación es robusto y sigue reglas estrictas para minimizar errores, priorizando la clasificación como `NO CLASIFICABLE` ante la duda.

- **Procesamiento y Normalización de Correos**:
  - Antes de la clasificación, el cuerpo del correo es **normalizado** para limpiar y estandarizar el contenido. Esto incluye:
    - Eliminación de firmas, saludos y metadatos.
    - Extracción de texto relevante de HTML.
    - Manejo de hilos de conversación para aislar el mensaje más reciente.
  - Esta normalización mejora la precisión del modelo de IA.

- **Gestión de Flujos de Trabajo (Workflow)**:
  - **Recepción de Webhooks**: La función Lambda está configurada para recibir notificaciones de **Microsoft Graph API** cuando llega un nuevo correo.
  - **Endpoint de Clasificación**: Procesa el correo, lo clasifica y, si la clasificación es `ALTA/BAJA`, lo mueve a una carpeta específica en el buzón (ej. "HIL").
  - **API Local (FastAPI)**: Incluye un endpoint (`/classify-email`) para pruebas locales, permitiendo clasificar un cuerpo de correo sin necesidad de un evento de Lambda.

- **Arquitectura Multi-Tenant**:
  - El sistema está diseñado para soportar múltiples "tenants" (clientes o suscripciones).
  - Puede obtener credenciales dinámicamente desde **DynamoDB** a partir de un `subscription_id` enviado en la solicitud, en lugar de depender únicamente de variables de entorno.

## 2. Inputs Esperados

El sistema procesa dos tipos principales de inputs:

### a) Evento de AWS Lambda (Webhook de Microsoft Graph)
- **Formato**: Un objeto JSON que representa un evento de API Gateway.
- **Contenido Clave**:
  - `httpMethod`: `POST`
  - `path`: La ruta de la solicitud (ej. `/move-to-hil`).
  - `body`: Un JSON que contiene la notificación del webhook de Microsoft Graph.
    - `value[0].resource`: Contiene el ID del mensaje de correo (`messageId`).
    - `subscription_id` (opcional, para modo multi-tenant): Identificador único para obtener credenciales.
  - `queryStringParameters`: Puede contener un `validationToken` para la validación inicial del webhook con Microsoft Graph.

### b) Solicitud a la API Local (FastAPI)
- **Endpoint**: `POST /classify-email`
- **Formato**: Un JSON con la siguiente estructura:
  ```json
  {
    "email_body": "Cuerpo del correo a clasificar..."
  }
  ```

## 3. Outputs Generados

### a) Respuesta de la Función Lambda
- **Validación de Webhook**:
  - **Código de Estado**: `200 OK`
  - **Cuerpo**: El `validationToken` recibido, en formato de texto plano.
- **Procesamiento Exitoso**:
  - **Código de Estado**: `200 OK`
  - **Cuerpo**: Un JSON indicando el resultado de la operación.
    ```json
    {
      "status": "success",
      "message": "Email processed and moved successfully."
    }
    ```
- **Errores**:
  - **Código de Estado**: `400`, `404`, `500`, etc.
  - **Cuerpo**: Un JSON con un mensaje de error descriptivo.
    ```json
    {
      "error": "El cuerpo de la solicitud no es un JSON válido"
    }
    ```

### b) Respuesta de la API Local
- **Endpoint**: `POST /classify-email`
- **Formato**: Un JSON con la clasificación obtenida.
  ```json
  {
    "classification": "ALTA/BAJA"
  }
  ```

### c) Acciones Secundarias (Side Effects)
- **Movimiento de Correos**: El correo procesado es movido a una carpeta específica en el buzón de Outlook (ej. "HIL").
- **Logs en CloudWatch**: La función Lambda genera logs detallados sobre su ejecución, incluyendo el método HTTP, la ruta, el resultado de la clasificación y cualquier error.

## 4. Dependencias y Configuración

### Dependencias Principales
El proyecto utiliza las siguientes bibliotecas de Python, gestionadas a través de `requirements.txt`:

- **Frameworks**:
  - `fastapi`: Para la API de pruebas locales.
  - `uvicorn`: Servidor ASGI para ejecutar FastAPI.
- **AWS**:
  - `boto3`: SDK de AWS para interactuar con servicios como DynamoDB y Lambda.
- **Microsoft Graph**:
  - `requests` / `httpx`: Para realizar llamadas a la API de Microsoft Graph.
- **IA y Procesamiento de Datos**:
  - `openai`: Cliente para interactuar con Azure OpenAI.
  - `pandas` y `numpy`: Utilizados en la normalización y análisis de datos del correo.
- **Configuración**:
  - `python-dotenv`: Para cargar variables de entorno desde un archivo `.env`.

### Configuración del Entorno
Para que el sistema funcione correctamente, se deben configurar las siguientes variables de entorno en un archivo `.env` (para desarrollo local) o en la configuración de la función Lambda en AWS.

```ini
# Credenciales de Azure OpenAI
AZURE_OPENAI_O1MINI_ENDPOINT="URL_DEL_ENDPOINT"
AZURE_OPENAI_O1MINI_API_KEY="API_KEY"
AZURE_OPENAI_O1MINI_API_VERSION="VERSION_DE_LA_API"
AZURE_OPENAI_DEPLOYMENT_NAME="gpt-4o-mini"

# Credenciales de la App de Microsoft Graph (para modo legacy)
MS_GRAPH_TENANT_ID="ID_DEL_TENANT"
MS_GRAPH_CLIENT_ID="ID_DEL_CLIENTE"
MS_GRAPH_CLIENT_SECRET="SECRETO_DEL_CLIENTE"
MS_GRAPH_USER_ID="ID_DEL_USUARIO_DEL_BUZON"

# Configuración del Forwarder
HIL_FOLDER_NAME="HIL"
```

### Configuración de AWS
- **Lambda**: La función principal (`lambda_handler` en `handler.py`) debe ser desplegada en AWS Lambda.
- **API Gateway**: Se necesita configurar un endpoint de API Gateway que actúe como trigger para la función Lambda.
- **DynamoDB** (para modo multi-tenant): Una tabla en DynamoDB para almacenar las credenciales de Microsoft Graph asociadas a cada `subscription_id`.
- **IAM Roles**: La función Lambda necesita permisos para:
  - Escribir logs en CloudWatch.
  - Acceder a la tabla de DynamoDB (si se usa el modo multi-tenant).
