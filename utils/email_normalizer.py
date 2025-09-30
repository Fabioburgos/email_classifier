# utils/email_normalizer.py -> 'Normalización de cuerpos de correo electrónico'

import re
import unicodedata
import pandas as pd
from typing import List, Dict

class EmailBodyNormalizer:
    """
    Normalizador de cuerpos de correo para estandarizar el texto
    y mejorar la clasificación automática.
    """
    
    def __init__(self):
        # Patrones de ruido común en emails
        self.noise_patterns = [
            r'Se comparte cuerpo del correo del usuario:.*?Nota:',
            r'Nota: se adjunta correo donde se brinde más información.*',
            r'Se adjunta correo con más detalle',
            r'Se adjunta cuerpo de correo:',
            r'INFORMACIÓN DEL USUARIO\..*?PASS: \*+',
            r'Nombre completo.*?País.*?Usuarios VPN.*?(\w+\s+\w+.*?\w+\.\w+.*?)*',
            r'Saludos,?\s*Gracias\.?',
            r'Quedamos atentos.*?Saludos cordiales\.',
            r'En espera de sus comentarios\.\s*Gracias',
            r'Quedo a la orden\s*Saludos',
            r'Contact Center - Almacenes Siman',
            r'T\. \d{4}-\d{4}',
            r'Sinceramente,',
            r'Buenos días,?|Buenas tardes,?|Buen día,?',
            r'Estimados:?',
            r'@\w+\s+\w+\s+\w+',
            r'Adjunto.*?formulario',
            r'Se adjunt[ao].*?formulario',
        ]
        
        # Patrones para extraer información estructurada
        self.structured_patterns = {
            'usuario': r'[Uu]suario:?\s*(\w+)',
            'nombre': r'[Nn]ombre:?\s*([A-Za-z\s]+)',
            'dui': r'DUI:?\s*(\d{8}-\d)',
            'telefono': r'[Tt]eléfono:?\s*(\d+)',
            'correo': r'[Cc]orreo:?\s*(\w+@\w+\.\w+)',
            'sistema': r'sistema|aplicación|app',
            'desbloqueo': r'desbloque[ao]',
            'renovacion': r'renovación|renovar',
            'creacion': r'creación|crear|nuevo',
            'baja': r'baja|dar de baja|desactivar',
            'cambio': r'cambio|modificar|actualizar',
            'acceso': r'acceso|acceder|autorización',
            'vpn': r'VPN',
            'licencia': r'licencia',
            'contraseña': r'contraseña|password|clave',
            'tarjeta': r'tarjeta',
        }
        
        # Stopwords específicas del dominio
        self.domain_stopwords = {
            'siman', 'almacenes', 'costa', 'rica', 'salvador', 'guatemala',
            'estimados', 'saludos', 'gracias', 'favor', 'apoyo', 'ayuda',
            'correo', 'formulario', 'adjunto', 'comparto', 'solicito',
            'buen', 'dia', 'buenas', 'tardes', 'buenos', 'dias',
            'nota', 'informacion', 'detalle', 'orden', 'atentos'
        }

    def remove_noise(self, text: str) -> str:
        """Elimina patrones de ruido comunes en los emails."""
        cleaned_text = text
        
        for pattern in self.noise_patterns:
            cleaned_text = re.sub(pattern, '', cleaned_text, flags=re.IGNORECASE | re.DOTALL)
        
        return cleaned_text.strip()

    def normalize_unicode(self, text: str) -> str:
        """Normaliza caracteres Unicode y acentos."""
        # Normalizar Unicode
        text = unicodedata.normalize('NFKD', text)
        # Remover acentos
        text = ''.join(c for c in text if not unicodedata.combining(c))
        return text

    def standardize_whitespace(self, text: str) -> str:
        """Estandariza espacios en blanco y saltos de línea."""
        # Reemplazar múltiples espacios con uno solo
        text = re.sub(r'\s+', ' ', text)
        # Remover espacios al inicio y final
        text = text.strip()
        return text

    def extract_key_actions(self, text: str) -> List[str]:
        """Extrae las acciones clave del texto."""
        actions = []
        text_lower = text.lower()
        
        action_keywords = {
            'crear': ['crear', 'creacion', 'nuevo', 'nueva', 'alta'],
            'modificar': ['modificar', 'cambiar', 'cambio', 'actualizar'],
            'desbloquear': ['desbloquear', 'desbloqueo', 'restablecer'],
            'renovar': ['renovar', 'renovacion'],
            'eliminar': ['eliminar', 'baja', 'dar de baja', 'desactivar'],
            'acceder': ['acceso', 'acceder', 'autorizacion', 'habilitar'],
            'solicitar': ['solicitar', 'solicitud', 'requiere', 'necesita']
        }
        
        for action, keywords in action_keywords.items():
            if any(keyword in text_lower for keyword in keywords):
                actions.append(action)
        
        return actions

    def extract_entities(self, text: str) -> Dict[str, List[str]]:
        """Extrae entidades estructuradas del texto."""
        entities = {}
        
        for entity_type, pattern in self.structured_patterns.items():
            if entity_type in ['sistema', 'desbloqueo', 'renovacion', 'creacion', 'baja', 'cambio', 'acceso', 'vpn', 'licencia', 'contraseña', 'tarjeta']:
                # Para conceptos, solo verificar presencia
                if re.search(pattern, text, re.IGNORECASE):
                    entities[entity_type] = ['presente']
            else:
                # Para datos específicos, extraer valores
                matches = re.findall(pattern, text, re.IGNORECASE)
                if matches:
                    entities[entity_type] = matches
        
        return entities

    def create_normalized_features(self, text: str) -> Dict[str, any]:
        """Crea características normalizadas del texto."""
        entities = self.extract_entities(text)
        actions = self.extract_key_actions(text)
        
        features = {
            'tiene_usuario': 'usuario' in entities,
            'tiene_nombre': 'nombre' in entities,
            'tiene_dui': 'dui' in entities,
            'tiene_sistema': 'sistema' in entities,
            'accion_crear': 'crear' in actions,
            'accion_modificar': 'modificar' in actions,
            'accion_desbloquear': 'desbloquear' in actions,
            'accion_renovar': 'renovar' in actions,
            'accion_eliminar': 'eliminar' in actions,
            'accion_acceder': 'acceder' in actions,
            'accion_solicitar': 'solicitar' in actions,
            'involucra_vpn': 'vpn' in entities,
            'involucra_licencia': 'licencia' in entities,
            'involucra_contraseña': 'contraseña' in entities,
            'involucra_tarjeta': 'tarjeta' in entities,
            'num_acciones': len(actions),
            'num_entidades': len(entities)
        }
        
        return features

    def normalize_email_body(self, text: str) -> Dict[str, any]:
        """
        Normaliza completamente el cuerpo del correo.
        Retorna tanto el texto normalizado como características estructuradas.
        """
        # Paso 1: Limpieza básica
        normalized_text = self.remove_noise(text)
        normalized_text = self.normalize_unicode(normalized_text)
        normalized_text = self.standardize_whitespace(normalized_text)
        
        # Paso 2: Extracción de características
        features = self.create_normalized_features(text)
        
        # Paso 3: Crear resumen estructurado
        entities = self.extract_entities(text)
        actions = self.extract_key_actions(text)
        
        # Paso 4: Generar texto normalizado final
        essential_text = self.extract_essential_content(normalized_text)
        
        return {
            'texto_normalizado': essential_text,
            'texto_limpio': normalized_text,
            'acciones': actions,
            'entidades': entities,
            'caracteristicas': features,
            'texto_original': text
        }

    def extract_essential_content(self, text: str) -> str:
        """Extrae solo el contenido esencial del correo."""
        # Remover frases de cortesía comunes
        courtesy_patterns = [
            r'buen día|buenos días|buenas tardes',
            r'estimados?:?',
            r'saludos,?\s*gracias',
            r'quedo a la orden',
            r'quedamos atentos',
            r'en espera de sus comentarios',
            r'un placer saludarle',
            r'agradeceré su ayuda',
            r'de su valiosa ayuda'
        ]
        
        essential_text = text
        for pattern in courtesy_patterns:
            essential_text = re.sub(pattern, '', essential_text, flags=re.IGNORECASE)
        
        # Limpiar espacios resultantes
        essential_text = self.standardize_whitespace(essential_text)
        
        return essential_text

    def batch_normalize(self, df: pd.DataFrame, text_column: str = 'descripcion') -> pd.DataFrame:
        """Normaliza un DataFrame completo de correos."""
        results = []
        
        for idx, row in df.iterrows():
            text = row[text_column]
            normalized = self.normalize_email_body(text)
            
            # Crear fila con datos normalizados
            new_row = row.copy()
            new_row['texto_normalizado'] = normalized['texto_normalizado']
            new_row['texto_limpio'] = normalized['texto_limpio']
            new_row['acciones_detectadas'] = '|'.join(normalized['acciones'])
            new_row['entidades_detectadas'] = '|'.join(normalized['entidades'].keys())
            
            # Agregar características como columnas
            for feature, value in normalized['caracteristicas'].items():
                new_row[f'feature_{feature}'] = value
                
            results.append(new_row)
        
        return pd.DataFrame(results)

# Función para análisis de normalización
def analyze_normalization_impact(original_df: pd.DataFrame, normalized_df: pd.DataFrame):
    """Analiza el impacto de la normalización en los datos."""
    print("=== ANÁLISIS DE NORMALIZACIÓN ===\n")
    
    # Estadísticas básicas
    print("1. ESTADÍSTICAS BÁSICAS:")
    print(f"   Emails procesados: {len(original_df)}")
    
    # Longitud promedio antes y después
    orig_lengths = original_df['descripcion'].str.len()
    norm_lengths = normalized_df['texto_normalizado'].str.len()
    
    print(f"   Longitud promedio original: {orig_lengths.mean():.1f} caracteres")
    print(f"   Longitud promedio normalizada: {norm_lengths.mean():.1f} caracteres")
    print(f"   Reducción promedio: {((orig_lengths.mean() - norm_lengths.mean()) / orig_lengths.mean() * 100):.1f}%")
    
    # Análisis de acciones detectadas
    print("\n2. ACCIONES MÁS COMUNES:")
    all_actions = []
    for actions_str in normalized_df['acciones_detectadas']:
        if pd.notna(actions_str) and actions_str:
            all_actions.extend(actions_str.split('|'))
    
    from collections import Counter
    action_counts = Counter(all_actions)
    for action, count in action_counts.most_common(10):
        print(f"   {action}: {count} veces")
    
    # Análisis de entidades
    print("\n3. ENTIDADES MÁS COMUNES:")
    all_entities = []
    for entities_str in normalized_df['entidades_detectadas']:
        if pd.notna(entities_str) and entities_str:
            all_entities.extend(entities_str.split('|'))
    
    entity_counts = Counter(all_entities)
    for entity, count in entity_counts.most_common(10):
        print(f"   {entity}: {count} veces")