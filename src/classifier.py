# src/classifier.py -> 'Clasificación avanzada de emails con normalización integrada'

import os
from openai import AzureOpenAI
from dotenv import load_dotenv
from utils.prompt_examples import EXAMPLES
from utils.email_normalizer import EmailBodyNormalizer

load_dotenv()

azure_endpoint = os.getenv('AZURE_OPENAI_O1MINI_ENDPOINT')
azure_api_key = os.getenv('AZURE_OPENAI_O1MINI_API_KEY')
azure_api_version = os.getenv('AZURE_OPENAI_O1MINI_API_VERSION')
azure_deployment_name = os.getenv('AZURE_OPENAI_DEPLOYMENT_NAME', 'gpt-4o-mini')  

if not all([azure_endpoint, azure_api_key, azure_api_version]):
    raise ValueError(
        "Las siguientes variables de entorno deben estar configuradas:\n"
        "- AZURE_OPENAI_O1MINI_ENDPOINT\n"
        "- AZURE_OPENAI_O1MINI_API_KEY\n"
        "- AZURE_OPENAI_O1MINI_API_VERSION"
    )

# INICIALIZAR CLIENTE DE AZURE OPENAI
client = AzureOpenAI(
    api_key = azure_api_key,
    api_version = azure_api_version,
    azure_endpoint = azure_endpoint
)

# INICIALIZAR NORMALIZADOR GLOBALMENTE
normalizer = EmailBodyNormalizer()

def build_prompt(email_body: str, normalized_data: dict = None) -> str:
    """
    Construye un prompt estructurado y optimizado para clasificación de emails.
    Ahora incluye información de normalización si está disponible.
    
    Args:
        email_body (str): Cuerpo del email original
        normalized_data (dict): Datos de normalización (opcional)
    
    Returns:
        str: Prompt completo para la clasificación
    """

    # 1. CONTEXTO DEL ROL
    context = """Eres un especialista en clasificación de solicitudes de gestión y soporte técnico para SIMAN en la plataforma IVANTI."""

    # 2. INSTRUCCIONES PRINCIPALES
    instructions = """
    TAREA: Analiza el siguiente correo electrónico y clasifícalo en una de estas categorías exactas:

    **CATEGORÍAS DISPONIBLES:**
    • ALTA/BAJA
    • NO CLASIFICABLE

    **REGLAS DE CLASIFICACIÓN ESTRICTAS:**
    1. Lee todo el contenido del correo cuidadosamente
    2. ALTA/BAJA REQUIERE **TODA** esta información:
       - Solicitud ESPECÍFICA de acción técnica/administrativa
       - Información COMPLETA para ejecutar (usuario/sistema/contexto)
       - Acción CONCRETA y PROCESABLE sin necesidad de más información
    3. NO CLASIFICABLE si falta CUALQUIERA de estos elementos:
       - El correo es ambiguo o incompleto
       - Es solo una pregunta/consulta sin solicitud de acción
       - Es informativo/notificación
       - Falta contexto crítico para ejecutar la acción
       - Solo dice "ayuda", "apoyo", "revisar" sin especificar QUÉ hacer exactamente
    4. CRITERIO CONSERVADOR: Ante la duda, clasifica como NO CLASIFICABLE
    5. Las palabras "solicito", "apoyo", "ayuda" NO son suficientes por sí solas para ser ALTA/BAJA"""

    # 3. DEFINICIONES DETALLADAS
    definitions = """
    **ALTA/BAJA** - Incluye TODAS las solicitudes de gestión y soporte técnico:

    **GESTIÓN DE USUARIOS:**
    • Incorporación/desvinculación de empleados
    • Creación/eliminación de usuarios y cuentas
    • Modificación de perfiles y permisos
    • Cambios de configuración de usuario
    • Activación/desactivación de servicios
    • Procesos de onboarding/offboarding

    **GESTIÓN DE ACCESOS:**
    • Asignación/revocación de accesos
    • Autorización para servicios (Internet, VPN, etc.)
    • Desbloqueo/bloqueo de usuarios
    • Cambios en niveles de acceso
    • Configuración de credenciales

    **SOPORTE TÉCNICO:**
    • Reset de contraseñas/MFA
    • Cambios de licencias (Office, software)
    • Liberación de pedidos/procesos atrapados
    • Modificación de configuraciones del sistema
    • Revisión de reportes/hilos/excepciones
    • Búsquedas en sistemas/bases de datos
    • Instalación/configuración de aplicaciones
    • Resolución de problemas técnicos
    • Validación de procesos/estados

    **GESTIÓN DE RECURSOS:**
    • Asignación de equipos/hardware
    • Configuración de red/WiFi
    • Cambios en aplicativos/sistemas
    • Modificación de estados/permisos
    • Actualización de información de usuario

    **NO CLASIFICABLE** - Usar cuando:
    • El correo es ambiguo o confuso SIN solicitud clara
    • FALTA información CRÍTICA para ejecutar la acción:
      - No especifica usuario/empleado afectado
      - No indica sistema/aplicación donde realizar la acción
      - No proporciona números de referencia (pedido, ticket, transacción)
      - No aclara contexto suficiente para proceder sin preguntar
    • Es solo una PREGUNTA o CONSULTA ("¿Podrían...?", "¿Alguien sabe...?")
    • El correo es puramente informativo (reportes, notificaciones, actualizaciones)
    • Solicitudes VAGAS: "ayuda con algo", "apoyo con un tema", "revisar X"
    • Las palabras "solicito", "apoyo", "ayuda" aparecen SOLAS sin contexto específico
    • Mensajes de saludo, felicitaciones, o comunicación general
    • Notificaciones automáticas del sistema
    • Correos con contenido corrupto o incoherente

    **IMPORTANTE:** Si al leer el correo te preguntas "¿Pero para quién?", "¿En qué sistema?",
    "¿Qué cambio específicamente?" → es NO CLASIFICABLE porque falta información"""

    # 4. PALABRAS CLAVE ESPECÍFICAS
    keywords = """
    **INDICADORES CLAVE PARA ALTA/BAJA:**

    **Acciones de Usuario:**
    - "alta", "baja", "crear", "eliminar", "activar", "desactivar"
    - "modificar", "cambiar", "actualizar", "reset", "restablecer"
    - "habilitar", "deshabilitar", "bloquear", "desbloquear"
    - "asignar", "revocar", "autorizar", "denegar"

    **Tipos de Solicitudes:**
    - "acceso", "usuario", "perfil", "permiso", "licencia"
    - "contraseña", "MFA", "credenciales", "configuración"
    - "instalación", "aplicativo", "sistema", "red", "WiFi"
    - "correo", "AD", "VPN", "internet", "servidor"

    **Acciones de Soporte:**
    - "apoyo", "ayuda", "soporte", "resolución", "revisión"
    - "liberar", "validar", "verificar", "buscar", "consultar"
    - "corregir", "solucionar", "reparar", "ajustar"
    - "proceso", "pedido", "reporte", "excepción", "hilo"

    **Contexto Técnico:**
    - "atrapado", "bloqueado", "no funciona", "error", "problema"
    - "formulario ABC", "ticket", "solicitud", "requerimiento"
    - "estado", "estatus", "configuración", "parámetro"
    - "base de datos", "oracle", "sistema", "plataforma"

    **Frases Indicativas:**
    - "solicito apoyo", "requiere ayuda", "necesito que", "favor de"
    - "se adjunta", "se comparte", "por favor", "urgente"
    - "modificando el estado", "cambio de usuario", "reset del MFA"
    - "liberando pedido", "revisión de reporte", "búsqueda en oracle"
    """

    # 5. EJEMPLOS DE CLASIFICACIÓN
    examples_section = "\n**EJEMPLOS DE CLASIFICACIÓN:**\n"

    # Ejemplos del archivo original (solo primeros 10 para hacer espacio a NO CLASIFICABLE)
    for i, example in enumerate(EXAMPLES[:10], 1):
        examples_section += f"\nEjemplo {i}:\n"
        examples_section += f"Correo: \"{example['Descripción']}\"\n"
        examples_section += f"Clasificación: {example['Clasificación']}\n"

    # Ejemplos adicionales de ALTA/BAJA (casos claros con contexto completo)
    additional_alta_baja_examples = [
        {
            'Descripción': "Solicito tu apoyo modificando el estado de estos pedidos que han quedado atrapados: #12345, #12346. Ya se encuentran ubicados en bodega.",
            'Clasificación': 'ALTA/BAJA',
            'Razón': 'SOLICITUD ESPECÍFICA con números de pedido y contexto claro'
        },
        {
            'Descripción': "Cambio de usuario Trainee de la presidencia (AD): María López. Reenvió formulario con corrección para que se le elimine el perfil de navegación y se le asigne perfil de vendedor.",
            'Clasificación': 'ALTA/BAJA',
            'Razón': 'SOLICITUD ESPECÍFICA con usuario identificado y acción clara'
        },
        {
            'Descripción': "Formulario ABC adjunto para usuario Juan Pérez: cambio de licencia Office de E3 a E5",
            'Clasificación': 'ALTA/BAJA',
            'Razón': 'SOLICITUD ESPECÍFICA con usuario y cambio exacto'
        },
        {
            'Descripción': "El usuario Carlos Gómez (carlos_gomez@siman.com) requiere reset del MFA de su cuenta de correo",
            'Clasificación': 'ALTA/BAJA',
            'Razón': 'SOLICITUD ESPECÍFICA con usuario identificado y acción clara'
        },
        {
            'Descripción': "Favor liberar pedido #98765 que se encuentra atrapado en VTEX y aun no viaja. Cliente esperando urgente.",
            'Clasificación': 'ALTA/BAJA',
            'Razón': 'SOLICITUD ESPECÍFICA con número de pedido y sistema identificado'
        }
    ]

    for i, example in enumerate(additional_alta_baja_examples, 11):
        examples_section += f"\nEjemplo {i} (ALTA/BAJA):\n"
        examples_section += f"Correo: \"{example['Descripción']}\"\n"
        examples_section += f"Clasificación: {example['Clasificación']}\n"
        examples_section += f"Razón: {example['Razón']}\n"

    # EJEMPLOS DE NO CLASIFICABLE (CRÍTICO - CASOS REALES DE FALSOS POSITIVOS)
    no_clasificable_examples = [
        {
            'Descripción': "Buenos días. Podrían enviar la clave de la VPN a mi o a @Violeta Esmeralda Gaitan Alvarenga. Saludos",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'Es una PREGUNTA/CONSULTA, no una solicitud de acción técnica específica'
        },
        {
            'Descripción': "Isaias favor de tu apoyo eliminando de POS el movimiento de Salidas varias y la anulación de salidas varias, este movimiento ha sido realizado por tienda de manera errónea.",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'Falta CONTEXTO ESPECÍFICO: no indica QUÉ movimientos exactos, números de transacción, o cómo ejecutar la acción'
        },
        {
            'Descripción': "Buen día estimados. Por este medio solicito su valioso apoyo en poder autorizar e instalar a la computadora asignada los siguientes programas: 1-Network Client, 2-exacqVision, 3-Axis Cam, 4-Auto Cad, 5-Foxit reader. Esto con el fin de poder realizar mis trabajos de la mejor manera.",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'Falta INFORMACIÓN CRÍTICA: no especifica usuario, equipo, justificación de negocio, ni autorizaciones. No se puede ejecutar sin más información'
        },
        {
            'Descripción': "Buen día. Solicito de su apoyo con cambio de estado para pedido por favor cliente a la espera de entrega. Quedo atenta. Saludos.",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'AMBIGUO: no especifica número de pedido, de qué estado a qué estado, ni en qué sistema'
        },
        {
            'Descripción': "Buen día. Solicitamos de su valioso apoyo en la revisión de los hilos abortados. @Mesa de Servicio favor su ayuda generando ticket a @Roberto Gomez",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'SOLICITUD VAGA: pide "revisar" sin especificar acción técnica concreta o qué hacer con los hilos'
        },
        {
            'Descripción': "Hola equipo, les comparto el reporte mensual de ventas. Adjunto el archivo Excel con los detalles. Saludos",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'INFORMATIVO: no hay solicitud de acción, solo comparte información'
        },
        {
            'Descripción': "¿Alguien sabe si el sistema de nómina estará disponible esta tarde?",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'CONSULTA: solo pregunta información, no solicita acción técnica'
        },
        {
            'Descripción': "Feliz cumpleaños a todo el equipo de TI! Gracias por su excelente trabajo este año.",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'COMUNICACIÓN GENERAL: mensaje de cortesía sin solicitud técnica'
        },
        {
            'Descripción': "Favor su apoyo con un tema. Necesito ayuda con algo urgente. Gracias.",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'EXTREMADAMENTE AMBIGUO: no especifica qué necesita ni qué acción tomar'
        },
        {
            'Descripción': "Se les informa que el servidor estará en mantenimiento el próximo sábado de 8am a 12pm. Gracias por su comprensión.",
            'Clasificación': 'NO CLASIFICABLE',
            'Razón': 'NOTIFICACIÓN: es informativo, no solicita ninguna acción'
        }
    ]

    for i, example in enumerate(no_clasificable_examples, 16):
        examples_section += f"\nEjemplo {i} (NO CLASIFICABLE):\n"
        examples_section += f"Correo: \"{example['Descripción']}\"\n"
        examples_section += f"Clasificación: {example['Clasificación']}\n"
        examples_section += f"Razón: {example['Razón']}\n"

    # 6. INFORMACIÓN DE NORMALIZACIÓN
    normalization_section = ""
    if normalized_data:
        normalization_section = "\n**ANÁLISIS ESTRUCTURADO DEL CORREO:**\n"
        
        # Mostrar estadísticas de limpieza
        if normalized_data.get('estadisticas'):
            stats = normalized_data['estadisticas']
            normalization_section += f"Texto limpiado: {stats['longitud_original']} -> {stats['longitud_final']} caracteres (reducción: {stats['reduccion_porcentaje']:.1f}%)\n"
        
        # Agregar acciones detectadas
        if normalized_data.get('acciones'):
            normalization_section += f"Acciones identificadas: {', '.join(normalized_data['acciones'])}\n"
        
        # Agregar entidades detectadas
        if normalized_data.get('entidades'):
            entities_list = []
            for entity_type, values in normalized_data['entidades'].items():
                if values and values != ['presente']:
                    entities_list.append(f"{entity_type}: {', '.join(values) if isinstance(values, list) else values}")
                elif values == ['presente']:
                    entities_list.append(entity_type)
            if entities_list:
                normalization_section += f"Entidades detectadas: {'; '.join(entities_list)}\n"
        
        # Agregar características relevantes
        if normalized_data.get('caracteristicas'):
            features = normalized_data['caracteristicas']
            relevant_features = []
            
            # Características de acciones
            if features.get('accion_crear'): relevant_features.append("creación")
            if features.get('accion_eliminar'): relevant_features.append("eliminación")
            if features.get('accion_modificar'): relevant_features.append("modificación")
            if features.get('accion_desbloquear'): relevant_features.append("desbloqueo")
            if features.get('accion_acceder'): relevant_features.append("acceso")
            
            # Características de entidades
            if features.get('tiene_usuario'): relevant_features.append("usuario específico")
            if features.get('involucra_vpn'): relevant_features.append("VPN")
            if features.get('involucra_contraseña'): relevant_features.append("contraseña")
            
            if relevant_features:
                normalization_section += f"Características relevantes: {', '.join(relevant_features)}\n"

    # 7. CRITERIOS DE DECISIÓN
    decision_criteria = """
    **CRITERIOS DE DECISIÓN ESTRICTOS:**

    **CLASIFICA COMO ALTA/BAJA SOLO SI CUMPLE **TODOS** ESTOS REQUISITOS:**
    ✅ Solicitud ESPECÍFICA de acción técnica/administrativa
    ✅ Se identifica CLARAMENTE qué hacer (crear, eliminar, cambiar, reset, liberar, etc.)
    ✅ Se proporciona CONTEXTO COMPLETO:
       - Para usuarios: nombre/correo/identificador del usuario
       - Para sistemas: nombre del sistema o aplicación
       - Para cambios: de qué a qué cambiar
       - Para problemas: número de ticket/pedido/transacción
    ✅ La acción es EJECUTABLE con la información proporcionada
    ✅ Hay formulario ABC adjunto O autorización explícita O detalle suficiente

    **EJEMPLOS VÁLIDOS DE ALTA/BAJA:**
    • "Reset MFA para usuario carlos_gomez@siman.com"
    • "Liberar pedido #12345 atrapado en VTEX"
    • "Crear usuario AD: María López, perfil vendedor, adjunto formulario"
    • "Cambiar licencia Office de E3 a E5 para juan_perez@siman.com"

    **CLASIFICA COMO NO CLASIFICABLE SI:**
    ❌ Falta información CRÍTICA para ejecutar (usuario, sistema, contexto)
    ❌ Es solo una PREGUNTA o CONSULTA ("¿Podrían...?", "¿Alguien sabe...?")
    ❌ Es INFORMATIVO (reportes, notificaciones, actualizaciones)
    ❌ Es AMBIGUO ("ayuda con algo", "apoyo con un tema", "revisar hilos")
    ❌ Solo dice "solicito apoyo" sin especificar QUÉ acción exacta tomar
    ❌ Solicitud VAGA: "instalar programas" sin decir para quién/dónde
    ❌ Comunicación general (saludos, felicitaciones, agradecimientos)
    ❌ El contenido está corrupto o es incoherente

    **EJEMPLOS INVÁLIDOS (NO CLASIFICABLE):**
    • "¿Podrían enviar la clave de VPN?" → PREGUNTA
    • "Apoyo eliminando movimiento de POS" → Falta contexto (¿cuál movimiento?)
    • "Instalar Network Client, exacqVision, etc." → Falta usuario/equipo
    • "Cambio de estado para pedido" → ¿Qué pedido? ¿Qué estado?
    • "Revisar hilos abortados" → ¿Qué hacer con ellos exactamente?

    **REGLA DE ORO:**
    Si NO tienes suficiente información para ejecutar la acción sin preguntar más detalles → NO CLASIFICABLE
    Las palabras "solicito", "apoyo", "ayuda" NO garantizan ALTA/BAJA → necesitas CONTEXTO COMPLETO"""

    # 8. FORMATO DE RESPUESTA
    response_format = """
    **FORMATO DE RESPUESTA:**
    Responde únicamente con una de estas opciones exactas:
    - ALTA/BAJA
    - NO CLASIFICABLE

    No incluyas explicaciones adicionales, solo la clasificación."""

    # 9. CORREO A CLASIFICAR
    # Usar el texto normalizado si está disponible, sino el original
    text_to_classify = normalized_data.get('texto_normalizado', email_body) if normalized_data else email_body
    
    email_to_classify = f"""
    **CORREO A CLASIFICAR:**
    {text_to_classify}

    **CLASIFICACIÓN:**"""

    # CONSTRUCCIÓN DEL PROMPT FINAL
    prompt = f"""{context}

    {instructions}

    {definitions}

    {keywords}

    {examples_section}

    {normalization_section}

    {decision_criteria}

    {response_format}

    {email_to_classify}"""
    
    return prompt

def classify_email(email_body: str, debug: bool = False) -> str:
    """
    Clasifica el cuerpo del correo electrónico utilizando Azure OpenAI con normalización integrada.
    """
    
    # PASO 1: NORMALIZAR EL EMAIL
    try:
        print(f"\n{'='*80}")
        print("CLASIFICACIÓN CON NORMALIZACIÓN MEJORADA")
        print(f"{'='*80}")

        normalized_data = normalizer.normalize_email_body(email_body)
        
        if debug:
            print(f"\nDEBUG - Texto original: {email_body}")
            print(f"DEBUG - Texto normalizado: {normalized_data['texto_normalizado']}")
            print(f"DEBUG - Reducción: {normalized_data['estadisticas']['reduccion_porcentaje']:.1f}%")
            print(f"DEBUG - Acciones detectadas: {normalized_data['acciones']}")
            print(f"DEBUG - Entidades detectadas: {list(normalized_data['entidades'].keys())}")
        
    except Exception as e:
        print(f"Warning: Error en normalización: {e}")
        normalized_data = None
    
    # PASO 2: CONSTRUIR EL PROMPT CON DATOS NORMALIZADOS
    prompt = build_prompt(email_body, normalized_data)

    # PASO 3: CLASIFICAR CON GPT CON PARÁMETROS OPTIMIZADOS
    try:
        response = client.chat.completions.create(
            model = azure_deployment_name,
            messages = [
                {
                    "role": "system",
                    "content": "Eres un clasificador CONSERVADOR de solicitudes técnicas. Solo clasifica como ALTA/BAJA si hay una solicitud ESPECÍFICA con TODA la información necesaria para ejecutarla (usuario, sistema, contexto completo). Si falta información crítica, es una pregunta/consulta, o es ambiguo → clasifica como NO CLASIFICABLE. Ante la duda, prefiere NO CLASIFICABLE. Las palabras 'solicito', 'apoyo', 'ayuda' no son suficientes por sí solas. Responde únicamente con la clasificación."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature = 0.05,  # Bajo para mayor consistencia
            max_tokens = 20,
            stop = ["\n", ".", "**", "Explicación"]
        )

        classification = response.choices[0].message.content.strip()
        
        # Limpieza y normalización de la respuesta
        classification = classification.replace('"', '').replace("'", '').replace('`', '')
        classification = classification.upper()

        # Mapeo RESTRICTIVO - Solo términos explícitos y claros
        classification_mapping = {
            # Mapeos explícitos ALTA/BAJA
            "ALTA DE PERSONAL": "ALTA/BAJA",
            "BAJA DE PERSONAL": "ALTA/BAJA",
            "ALTA DE USUARIO": "ALTA/BAJA",
            "BAJA DE USUARIO": "ALTA/BAJA",
            "ALTA/BAJA": "ALTA/BAJA",
            "ALTA": "ALTA/BAJA",
            "BAJA": "ALTA/BAJA",
            "NUEVO INGRESO": "ALTA/BAJA",

            # Mapeos explícitos NO CLASIFICABLE
            "NO CLASIFICABLE": "NO CLASIFICABLE",
            "AMBIGUO": "NO CLASIFICABLE",
            "CONFUSO": "NO CLASIFICABLE",
            "INCIERTO": "NO CLASIFICABLE",
            "PREGUNTA": "NO CLASIFICABLE",
            "CONSULTA": "NO CLASIFICABLE",
            "INFORMATIVO": "NO CLASIFICABLE",
            "INCOMPLETO": "NO CLASIFICABLE",
            "FALTA INFORMACIÓN": "NO CLASIFICABLE",
            "FALTA CONTEXTO": "NO CLASIFICABLE"
        }

        # Normalización usando el mapeo
        if classification in classification_mapping:
            final_classification = classification_mapping[classification]
        # Verificación ESTRICTA por palabras NO CLASIFICABLE (prioridad)
        elif any(word in classification for word in [
            "NO", "CLASIFICABLE", "AMBIGUO", "CONFUSO", "INCIERTO",
            "PREGUNTA", "CONSULTA", "INFORMATIVO", "FALTA", "INCOMPLETO",
            "VAGO", "INSUFICIENTE", "INDEFINIDO"
        ]):
            final_classification = "NO CLASIFICABLE"
        # Verificación RESTRICTIVA por acciones específicas de ALTA/BAJA
        elif any(keyword in classification for keyword in [
            "ALTA DE", "BAJA DE", "CREAR USUARIO", "ELIMINAR USUARIO",
            "RESET MFA", "LIBERAR PEDIDO", "CAMBIAR LICENCIA"
        ]):
            final_classification = "ALTA/BAJA"
        else:
            # CRITERIO CONSERVADOR: Si no está claro → NO CLASIFICABLE por defecto
            # Solo aceptar ALTA/BAJA si la respuesta contiene términos muy específicos
            alta_baja_keywords = ["ALTA", "BAJA", "CREAR", "ELIMINAR", "RESET", "LIBERAR"]
            if any(keyword in classification for keyword in alta_baja_keywords):
                final_classification = "ALTA/BAJA"
            else:
                # POR DEFECTO: NO CLASIFICABLE (criterio conservador)
                final_classification = "NO CLASIFICABLE"
        
        if debug:
            print(f"DEBUG - Respuesta del modelo: '{classification}'")
            print(f"DEBUG - Clasificación final: '{final_classification}'")
        
        print(f"\n{'='*80}")
        print(f"RESULTADO: {final_classification}")
        print(f"{'='*80}\n")
        
        return final_classification
            
    except Exception as e:
        print(f"Error al clasificar correo: {e}")
        return "ERROR"

# FUNCIÓN AUXILIAR PARA ANÁLISIS
def analyze_email_structure(email_body: str) -> dict:
    """
    Analiza la estructura de un email sin clasificarlo.
    Útil para debugging y análisis.
    
    Args:
        email_body (str): Contenido del correo
        
    Returns:
        dict: Datos de análisis estructurado
    """
    return normalizer.normalize_email_body(email_body)

# FUNCIÓN PARA CLASIFICACIÓN CON ANÁLISIS COMPLETO
def classify_email_with_analysis(email_body: str) -> dict:
    """
    Clasifica un email y retorna análisis completo.
    
    Args:
        email_body (str): Contenido del correo
        
    Returns:
        dict: Clasificación y análisis completo
    """
    # Normalizar
    normalized_data = normalizer.normalize_email_body(email_body)
    
    # Clasificar
    classification = classify_email(email_body)
    
    # Retornar análisis completo
    return {
        'clasificacion': classification,
        'texto_original': email_body,
        'texto_normalizado': normalized_data['texto_normalizado'],
        'acciones_detectadas': normalized_data['acciones'],
        'entidades_detectadas': normalized_data['entidades'],
        'caracteristicas': normalized_data['caracteristicas'],
        'longitud_original': len(email_body),
        'longitud_normalizada': len(normalized_data['texto_normalizado']),
        'reduccion_texto': len(email_body) - len(normalized_data['texto_normalizado'])
    }

# MANTENER COMPATIBILIDAD CON VERSIÓN ANTERIOR
def classify_email_legacy(email_body: str) -> str:
    """
    Versión legacy sin normalización para comparación.
    """
    prompt = build_prompt(email_body)  # Sin normalized_data
    
    try:
        response = client.chat.completions.create(
            model = azure_deployment_name,
            messages = [
                {
                    "role": "system", 
                    "content": "Eres un especialista en clasificación de solicitudes de gestión de personal. Responde únicamente con la clasificación solicitada, sin explicaciones adicionales."
                },
                {
                    "role": "user", 
                    "content": prompt
                }
            ],
            temperature = 0.1, 
            max_tokens = 15,  
            stop = ["\n", ".", "**"] 
        )
        # ... resto del procesamiento igual
        classification = response.choices[0].message.content.strip()
        # ... mapeo igual
        return classification
        
    except Exception as e:
        print(f"Error al clasificar correo: {e}")
        return "ERROR"