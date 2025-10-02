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

    **REGLAS DE CLASIFICACIÓN:**
    1. Lee todo el contenido del correo cuidadosamente
    2. Identifica si hay una solicitud ESPECÍFICA y CLARA de acción técnica/administrativa
    3. ALTA/BAJA solo si hay una solicitud concreta y procesable
    4. NO CLASIFICABLE si el correo es ambiguo, informativo, o no tiene solicitud clara
    5. CRITERIO BALANCEADO: Debe haber una solicitud evidente para ser ALTA/BAJA"""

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
    • No hay suficiente información para determinar QUÉ acción se solicita
    • El correo es puramente informativo (reportes, notificaciones, actualizaciones)
    • El contenido no relaciona con solicitudes técnicas o administrativas
    • Mensajes de saludo, felicitaciones, o comunicación general
    • Correos que solo preguntan por información sin solicitar acción
    • Notificaciones automáticas del sistema
    • Correos con contenido corrupto o incoherente"""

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
    
    # Ejemplos del archivo original
    for i, example in enumerate(EXAMPLES[:15], 1):
        examples_section += f"\nEjemplo {i}:\n"
        examples_section += f"Correo: \"{example['Descripción']}\"\n"
        examples_section += f"Clasificación: {example['Clasificación']}\n"
    
    # Ejemplos adicionales basados en los casos problemáticos
    additional_examples = [
        {
            'Descripción': "Solicito tu apoyo modificando el estado de estos pedidos que han quedado atrapados, ya se encuentran ubicados",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "Cambio de usuario Trainee de la presidencia (AD). Reenvió formulario con corrección para que se le elimine el perfil de navegación",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "Formulario ABC de los accesos de las computadoras, es solo cambio de licencia Office, cambiar a E5",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "EL usuario, requiere el reset del MFA de la cuenta de correo elisa_tobar@siman.com",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "Validar Hilos Abortados. Se identificaron los siguientes hilos con estatus started, aborted in process",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "búsqueda en oracle de usuario. solicito de su ayuda con el tema de poder solucionar un pequeño inconveniente",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "me ayuda liberando pedido ya que se encuentra atrapado en vtex y aun no viaja",
            'Clasificación': 'ALTA/BAJA'
        },
        {
            'Descripción': "Su apoyo en revisión de reporte automático de excepciones. Llega en blanco.",
            'Clasificación': 'ALTA/BAJA'
        }
    ]
    
    for i, example in enumerate(additional_examples, 16):
        examples_section += f"\nEjemplo {i}:\n"
        examples_section += f"Correo: \"{example['Descripción']}\"\n"
        examples_section += f"Clasificación: {example['Clasificación']}\n"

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
    **CRITERIOS DE DECISIÓN:**
    
    **CLASIFICA COMO ALTA/BAJA SI:**
    • Hay una solicitud ESPECÍFICA y CLARA de acción técnica/administrativa
    • Se usa lenguaje imperativo: "solicito", "requiere", "necesito", "favor de"
    • Se menciona modificación, cambio, reset, liberación, revisión CON contexto específico
    • Se adjunta formulario ABC o documentación técnica
    • Hay problemas técnicos específicos que requieren solución
    • Se mencionan usuarios, accesos, permisos, sistemas con solicitud clara
    • Hay referencias a procesos bloqueados/atrapados que necesitan liberación
    
    **CLASIFICA COMO NO CLASIFICABLE SI:**
    • El correo solo informa sin solicitar acción específica
    • La solicitud es ambigua o no está clara
    • Es comunicación general, saludo, o mensaje informativo
    • No hay contexto suficiente para entender qué se necesita
    • El contenido está corrupto o es incoherente
    • Son notificaciones automáticas del sistema
    • Solo se pregunta por información sin solicitar acción
    
    **REGLA DE EQUILIBRIO:** Debe haber una solicitud evidente y procesable para ser ALTA/BAJA"""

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
                    "content": "Eres un especialista en clasificación de solicitudes de gestión y soporte técnico. Tu objetivo es identificar CUALQUIER solicitud de acción técnica o administrativa como ALTA/BAJA. Solo usa NO CLASIFICABLE si el correo es completamente ambiguo. Responde únicamente con la clasificación solicitada."
                },
                {
                    "role": "user", 
                    "content": prompt
                }
            ],
            temperature = 0.05,  # Reducido para mayor consistencia
            max_tokens = 20,     # Aumentado ligeramente
            stop = ["\n", ".", "**", "Explicación"] 
        )

        classification = response.choices[0].message.content.strip()
        
        # Limpieza y normalización de la respuesta
        classification = classification.replace('"', '').replace("'", '').replace('`', '')
        classification = classification.upper()
        
        # Mapeo ampliado de posibles variaciones
        classification_mapping = {
            "ALTA DE PERSONAL": "ALTA/BAJA",
            "BAJA DE PERSONAL": "ALTA/BAJA",
            "ALTA DE USUARIO": "ALTA/BAJA",
            "BAJA DE USUARIO": "ALTA/BAJA",
            "ALTA/BAJA": "ALTA/BAJA",
            "ALTA": "ALTA/BAJA",
            "BAJA": "ALTA/BAJA",
            "NUEVO INGRESO": "ALTA/BAJA",
            "INGRESO": "ALTA/BAJA",
            "INCORPORACIÓN": "ALTA/BAJA",
            "DESVINCULACIÓN": "ALTA/BAJA",
            "RETIRO": "ALTA/BAJA",
            "TERMINACIÓN": "ALTA/BAJA",
            "MODIFICACIÓN": "ALTA/BAJA",
            "CAMBIO": "ALTA/BAJA",
            "RESET": "ALTA/BAJA",
            "LIBERACIÓN": "ALTA/BAJA",
            "REVISIÓN": "ALTA/BAJA",
            "SOPORTE": "ALTA/BAJA",
            "APOYO": "ALTA/BAJA",
            "AYUDA": "ALTA/BAJA",
            "GESTIÓN": "ALTA/BAJA",
            "CONFIGURACIÓN": "ALTA/BAJA",
            "ACCESO": "ALTA/BAJA",
            "USUARIO": "ALTA/BAJA",
            "PERFIL": "ALTA/BAJA",
            "PERMISO": "ALTA/BAJA",
            "LICENCIA": "ALTA/BAJA",
            "CONTRASEÑA": "ALTA/BAJA",
            "MFA": "ALTA/BAJA",
            "NO CLASIFICABLE": "NO CLASIFICABLE",
            "AMBIGUO": "NO CLASIFICABLE",
            "CONFUSO": "NO CLASIFICABLE",
            "INCIERTO": "NO CLASIFICABLE"
        }
        
        # Normalización usando el mapeo
        if classification in classification_mapping:
            final_classification = classification_mapping[classification]
        # Verificación por palabras clave técnicas
        elif any(keyword in classification for keyword in [
            "ALTA", "BAJA", "CREAR", "ELIMINAR", "MODIFICAR", "CAMBIAR", 
            "RESET", "LIBERAR", "REVISAR", "APOYO", "AYUDA", "SOPORTE",
            "ACCESO", "USUARIO", "PERFIL", "PERMISO", "LICENCIA", "MFA",
            "CONFIGURAR", "INSTALAR", "ACTIVAR", "DESACTIVAR", "BLOQUEAR",
            "DESBLOQUEAR", "ASIGNAR", "REVOCAR", "AUTORIZAR"
        ]):
            final_classification = "ALTA/BAJA"
        # Verificación por palabras de no clasificación
        elif any(word in classification for word in ["NO", "CLASIFICABLE", "AMBIGUO", "CONFUSO", "INCIERTO"]):
            final_classification = "NO CLASIFICABLE"
        else:
            # CRITERIO PERMISIVO: Si no se puede determinar claramente, prefiere ALTA/BAJA
            # ya que la mayoría de correos en este contexto son solicitudes técnicas
            if len(classification) > 0 and not any(neg in classification for neg in ["ERROR", "FAIL", "INVALID"]):
                final_classification = "ALTA/BAJA"
            else:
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