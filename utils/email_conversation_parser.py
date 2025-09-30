# utils/email_conversation_parser.py -> 'Parser de conversaciones de email'

import re
import html
import logging
from typing import List, Dict, Optional

class EmailConversationParser:
    """
    Parser robusto para extraer historial de conversaciones de emails anidados.
    Maneja múltiples formatos de clientes de email (Outlook, Gmail, Apple Mail, etc.)
    """
    
    def __init__(self):
        # Configurar logging
        self.logger = logging.getLogger(__name__)
        
        # Patrones de separadores por cliente de email
        self.separators = {
            'outlook': [
                r'<hr[^>]*>',  # HTML separator
                r'-----*\s*Original Message\s*-----*',
                r'-----*\s*Mensaje original\s*-----*',
                r'From:\s*.+?\r?\n',  # Outlook format
                r'De:\s*.+?\r?\n',    # Spanish Outlook
                # Nuevos patrones específicos para Outlook
                r'<div id="divRplyFwdMsg"[^>]*>',
                r'<div[^>]*id="x_divRplyFwdMsg"[^>]*>',
                r'<div[^>]*id="x_x_divRplyFwdMsg"[^>]*>',
                r'<b>From:</b>',
                r'<b>De:</b>',
            ],
            'gmail': [
                r'On\s+.+?\d{4}.+?wrote:',  # "On [date] [sender] wrote:"
                r'El\s+.+?\d{4}.+?escribió:',  # Spanish Gmail
                r'2\d{3}-\d{2}-\d{2}.+?<.+?@.+?>',  # Gmail forward format
            ],
            'apple_mail': [
                r'Begin forwarded message:',
                r'Inicio del mensaje reenviado:',
                r'>\s*On\s+.+?\d{4}.+?wrote:',
            ],
            'thunderbird': [
                r'----+\s*Forwarded Message\s*----+',
                r'----+\s*Mensaje Reenviado\s*----+',
            ],
            'generic': [
                r'<div[^>]*class[^>]*gmail_quote[^>]*>',  # Gmail quote div
                r'<blockquote[^>]*>',  # Generic blockquote
                r'^\s*>\s*',  # Quote markers (> at start of line)
            ]
        }
        
        # Patrones de headers de email
        self.header_patterns = [
            r'From:\s*(.+?)(?:\r?\n|$)',
            r'De:\s*(.+?)(?:\r?\n|$)',
            r'To:\s*(.+?)(?:\r?\n|$)',
            r'Para:\s*(.+?)(?:\r?\n|$)',
            r'Subject:\s*(.+?)(?:\r?\n|$)',
            r'Asunto:\s*(.+?)(?:\r?\n|$)',
            r'Date:\s*(.+?)(?:\r?\n|$)',
            r'Fecha:\s*(.+?)(?:\r?\n|$)',
            r'Sent:\s*(.+?)(?:\r?\n|$)',
            r'Enviado:\s*(.+?)(?:\r?\n|$)',
        ]
        
        # Patrones para limpiar contenido
        self.cleanup_patterns = [
            (r'<[^>]+>', ''),  # Remove HTML tags
            (r'&nbsp;', ' '),
            (r'&amp;', '&'),
            (r'&lt;', '<'),
            (r'&gt;', '>'),
            (r'&quot;', '"'),
            (r'\r?\n\s*\r?\n', '\n'),  # Multiple newlines to single
            (r'[ \t]+', ' '),  # Multiple spaces to single
        ]

    def extract_conversation_history(self, body_html: str, body_plain: str = None) -> List[Dict]:
        """
        Extrae el historial de conversación de un email.
        
        Args:
            body_html: Contenido HTML del email
            body_plain: Contenido texto plano (opcional)
            
        Returns:
            Lista de diccionarios con información de cada mensaje en el historial
        """
        try:
            self.logger.info("Iniciando extracción de historial de conversación")
            
            if not body_html and not body_plain:
                self.logger.warning("No hay contenido para procesar")
                return []
            
            # Usar HTML primero, fallback a texto plano
            primary_content = body_html if body_html else body_plain
            is_html = bool(body_html)
            
            # Detectar tipo de cliente de email
            client_type = self._detect_email_client(primary_content)
            self.logger.info(f"Cliente de email detectado: {client_type}")
            
            # Para Outlook HTML, usar método especializado
            if client_type == 'outlook' and is_html:
                messages = self._parse_outlook_html_conversation(primary_content)
            else:
                # Buscar separador de conversación
                separator_info = self._find_conversation_separator(primary_content, client_type)
                
                if not separator_info['found']:
                    self.logger.info("No se encontró separador de conversación")
                    return []
                
                # Extraer contenido del historial
                history_content = primary_content[separator_info['position']:]
                
                if is_html:
                    history_content = self._html_to_text(history_content)
                
                # Parsear mensajes individuales
                messages = self._parse_individual_messages(history_content, client_type)
            
            self.logger.info(f"Extraídos {len(messages)} mensajes del historial")
            return messages
            
        except Exception as e:
            self.logger.error(f"Error extrayendo historial: {str(e)}")
            return []

    def _parse_outlook_html_conversation(self, html_content: str) -> List[Dict]:
        """
        Parser especializado para conversaciones HTML de Outlook
        """
        try:
            messages = []
            
            # Dividir por las etiquetas <hr> que separan mensajes en Outlook
            hr_pattern = r'<hr[^>]*>'
            parts = re.split(hr_pattern, html_content, flags=re.IGNORECASE)
            
            for i, part in enumerate(parts):
                if not part.strip():
                    continue
                
                # Buscar información del mensaje en cada parte
                message_info = self._extract_outlook_html_message(part, i)
                if message_info and message_info.get('content'):
                    messages.append(message_info)
            
            return messages
            
        except Exception as e:
            self.logger.error(f"Error parseando HTML de Outlook: {str(e)}")
            return []

    def _extract_outlook_html_message(self, html_block: str, sequence: int) -> Optional[Dict]:
        """
        Extrae información de un bloque HTML de mensaje de Outlook
        """
        try:
            message_info = {
                'from': None,
                'to': None,
                'subject': None,
                'date': None,
                'content': None,
                'client_type': 'outlook',
                'sequence': sequence + 1
            }
            
            # Buscar headers en formato HTML de Outlook
            # From
            from_match = re.search(r'<b>From:</b>\s*([^<]+)', html_block, re.IGNORECASE)
            if from_match:
                message_info['from'] = self._clean_email_address(from_match.group(1))
            
            # To
            to_match = re.search(r'<b>To:</b>\s*([^<]+)', html_block, re.IGNORECASE)
            if to_match:
                message_info['to'] = self._clean_email_address(to_match.group(1))
            
            # Subject
            subject_match = re.search(r'<b>Subject:</b>\s*([^<]+)', html_block, re.IGNORECASE)
            if subject_match:
                message_info['subject'] = subject_match.group(1).strip()
            
            # Date/Sent
            date_match = re.search(r'<b>Sent:</b>\s*([^<]+)', html_block, re.IGNORECASE)
            if date_match:
                message_info['date'] = date_match.group(1).strip()
            
            # Extraer contenido real del mensaje
            content = self._extract_outlook_message_content(html_block)
            
            if content and len(content.strip()) > 10:
                message_info['content'] = content.strip()
                message_info['has_headers'] = any([
                    message_info['from'], 
                    message_info['to'], 
                    message_info['subject'], 
                    message_info['date']
                ])
                return message_info
            
            return None
            
        except Exception as e:
            self.logger.error(f"Error extrayendo mensaje HTML de Outlook: {str(e)}")
            return None

    def _extract_outlook_message_content(self, html_block: str) -> str:
        """
        Extrae el contenido real del mensaje de un bloque HTML de Outlook
        """
        try:
            # Buscar divs con contenido del mensaje
            content_patterns = [
                r'<div[^>]*class="elementToProof"[^>]*>(.*?)</div>',
                r'<div[^>]*class="x_elementToProof"[^>]*>(.*?)</div>',
                r'<div[^>]*class="x_x_elementToProof"[^>]*>(.*?)</div>',
                r'<div[^>]*class="x_x_x_elementToProof"[^>]*>(.*?)</div>',
            ]
            
            for pattern in content_patterns:
                match = re.search(pattern, html_block, re.IGNORECASE | re.DOTALL)
                if match:
                    content = match.group(1)
                    # Limpiar HTML
                    content = self._html_to_text(content)
                    if content.strip():
                        return content.strip()
            
            # Si no encuentra patrones específicos, extraer todo el texto
            text_content = self._html_to_text(html_block)
            
            # Remover headers comunes
            lines = text_content.split('\n')
            content_lines = []
            skip_next = False
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                # Saltar líneas de headers
                if any(header in line.lower() for header in ['from:', 'to:', 'sent:', 'subject:', 'de:', 'para:', 'enviado:', 'asunto:']):
                    skip_next = True
                    continue
                
                if skip_next and ('@' in line or 'outlook.com' in line or 'gmail.com' in line):
                    skip_next = False
                    continue
                
                content_lines.append(line)
            
            return '\n'.join(content_lines).strip()
            
        except Exception as e:
            self.logger.error(f"Error extrayendo contenido: {str(e)}")
            return ""

    def _detect_email_client(self, content: str) -> str:
        """
        Detecta el cliente de email basado en patrones característicos
        """
        content_lower = content.lower()
        
        # Outlook indicators
        if any(indicator in content_lower for indicator in [
            'microsoft outlook', 'outlook.com', 'original message',
            'mensaje original', '<hr', 'divrplyfwdmsg', 'elementtoproof'
        ]):
            return 'outlook'
        
        # Gmail indicators
        if any(indicator in content_lower for indicator in [
            'gmail.com', 'googlemail.com', 'gmail_quote',
            'on 20', 'wrote:', 'escribió:'
        ]):
            return 'gmail'
        
        # Apple Mail indicators
        if any(indicator in content_lower for indicator in [
            'icloud.com', 'me.com', 'mac.com', 'begin forwarded message'
        ]):
            return 'apple_mail'
        
        # Thunderbird indicators
        if 'forwarded message' in content_lower:
            return 'thunderbird'
            
        return 'generic'

    def _find_conversation_separator(self, content: str, client_type: str) -> Dict:
        """
        Encuentra el separador que indica inicio del historial de conversación
        """
        separator_patterns = []
        
        # Agregar patrones específicos del cliente
        if client_type in self.separators:
            separator_patterns.extend(self.separators[client_type])
        
        # Agregar patrones genéricos
        separator_patterns.extend(self.separators['generic'])
        
        # Buscar el primer separador encontrado
        earliest_match = None
        earliest_position = len(content)
        
        for pattern in separator_patterns:
            try:
                match = re.search(pattern, content, re.MULTILINE | re.IGNORECASE | re.DOTALL)
                if match and match.start() < earliest_position:
                    earliest_match = match
                    earliest_position = match.start()
            except re.error:
                continue
        
        if earliest_match:
            return {
                'found': True,
                'position': earliest_position,
                'separator': earliest_match.group(0),
                'pattern_used': pattern
            }
        
        return {'found': False}

    def _html_to_text(self, html_content: str) -> str:
        """
        Convierte HTML a texto plano de manera robusta
        """
        try:
            # Decodificar entidades HTML
            text = html.unescape(html_content)
            
            # Aplicar patrones de limpieza
            for pattern, replacement in self.cleanup_patterns:
                text = re.sub(pattern, replacement, text, flags=re.MULTILINE | re.IGNORECASE)
            
            return text.strip()
            
        except Exception as e:
            self.logger.error(f"Error convirtiendo HTML: {str(e)}")
            return html_content

    def _parse_individual_messages(self, history_content: str, client_type: str) -> List[Dict]:
        """
        Parsea mensajes individuales del historial
        """
        messages = []
        
        try:
            # Estrategias de división según cliente
            if client_type == 'outlook':
                message_blocks = self._split_outlook_messages(history_content)
            elif client_type == 'gmail':
                message_blocks = self._split_gmail_messages(history_content)
            else:
                message_blocks = self._split_generic_messages(history_content)
            
            # Procesar cada bloque
            for i, block in enumerate(message_blocks):
                if not block.strip():
                    continue
                
                message_info = self._extract_message_info(block, client_type)
                if message_info and message_info.get('content'):
                    message_info['sequence'] = i + 1
                    messages.append(message_info)
            
            return messages
            
        except Exception as e:
            self.logger.error(f"Error parseando mensajes: {str(e)}")
            return []

    def _split_outlook_messages(self, content: str) -> List[str]:
        """
        División específica para mensajes de Outlook
        """
        # Buscar patrones típicos de Outlook
        patterns = [
            r'\n(?=From:\s*.+?(?:\r?\n|$))',
            r'\n(?=De:\s*.+?(?:\r?\n|$))',
            r'-----+\s*Original Message\s*-----+',
            r'-----+\s*Mensaje original\s*-----+',
        ]
        
        for pattern in patterns:
            try:
                blocks = re.split(pattern, content, flags=re.MULTILINE | re.IGNORECASE)
                if len(blocks) > 1:
                    return [block.strip() for block in blocks if block.strip()]
            except:
                continue
        
        return [content.strip()] if content.strip() else []

    def _split_gmail_messages(self, content: str) -> List[str]:
        """
        División específica para mensajes de Gmail
        """
        # Gmail usa patrones como "On [date], [person] wrote:"
        pattern = r'\n(?=On\s+.+?\d{4}.+?wrote:|El\s+.+?\d{4}.+?escribió:)'
        
        try:
            blocks = re.split(pattern, content, flags=re.MULTILINE | re.IGNORECASE)
            return [block.strip() for block in blocks if block.strip()]
        except:
            return [content.strip()] if content.strip() else []

    def _split_generic_messages(self, content: str) -> List[str]:
        """
        División genérica para otros clientes
        """
        # Intentar varios patrones comunes
        patterns = [
            r'\n(?=From:\s*.+?(?:\r?\n|$))',
            r'\n(?=De:\s*.+?(?:\r?\n|$))',
            r'\n(?=On\s+.+?\d{4}.+?wrote:)',
            r'\n(?=El\s+.+?\d{4}.+?escribió:)',
            r'>{3,}\s*',  # Multiple quote markers
        ]
        
        for pattern in patterns:
            try:
                blocks = re.split(pattern, content, flags=re.MULTILINE | re.IGNORECASE)
                if len(blocks) > 1:
                    return [block.strip() for block in blocks if block.strip()]
            except:
                continue
        
        return [content.strip()] if content.strip() else []

    def _extract_message_info(self, message_block: str, client_type: str) -> Optional[Dict]:
        """
        Extrae información estructurada de un bloque de mensaje
        """
        try:
            message_info = {
                'from': None,
                'to': None,
                'subject': None,
                'date': None,
                'content': None,
                'client_type': client_type
            }
            
            lines = message_block.split('\n')
            content_lines = []
            headers_found = 0
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                # Buscar headers
                header_found = False
                for pattern in self.header_patterns:
                    match = re.match(pattern, line, re.IGNORECASE)
                    if match:
                        header_value = match.group(1).strip()
                        
                        if pattern.lower().startswith(('from:', 'de:')):
                            message_info['from'] = self._clean_email_address(header_value)
                        elif pattern.lower().startswith(('to:', 'para:')):
                            message_info['to'] = self._clean_email_address(header_value)
                        elif pattern.lower().startswith(('subject:', 'asunto:')):
                            message_info['subject'] = header_value
                        elif pattern.lower().startswith(('date:', 'fecha:', 'sent:', 'enviado:')):
                            message_info['date'] = header_value
                        
                        headers_found += 1
                        header_found = True
                        break
                
                # Si no es header, es contenido
                if not header_found:
                    content_lines.append(line)
            
            # Construir contenido
            content = '\n'.join(content_lines).strip()
            
            # Solo devolver si tiene contenido útil
            if content and len(content) > 10:  # Mínimo 10 caracteres
                message_info['content'] = content
                message_info['has_headers'] = headers_found > 0
                return message_info
            
            return None
            
        except Exception as e:
            self.logger.error(f"Error extrayendo info del mensaje: {str(e)}")
            return None

    def _clean_email_address(self, email_string: str) -> str:
        """
        Limpia y extrae dirección de email de strings como "Name <email@domain.com>"
        """
        try:
            # Buscar email en formato <email@domain.com>
            email_match = re.search(r'<([^>]+@[^>]+)>', email_string)
            if email_match:
                return email_match.group(1).strip()
            
            # Buscar email directo
            email_match = re.search(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', email_string)
            if email_match:
                return email_match.group(0).strip()
            
            # Si no encuentra email, devolver string limpio
            return email_string.strip()
            
        except:
            return email_string.strip()

    def get_conversation_summary(self, messages: List[Dict]) -> Dict:
        """
        Genera un resumen de la conversación
        """
        if not messages:
            return {'total_messages': 0, 'participants': [], 'date_range': None}
        
        participants = set()
        dates = []
        
        for msg in messages:
            if msg.get('from'):
                participants.add(msg['from'])
            if msg.get('date'):
                dates.append(msg['date'])
        
        return {
            'total_messages': len(messages),
            'participants': list(participants),
            'date_range': {
                'oldest': min(dates) if dates else None,
                'newest': max(dates) if dates else None
            },
            'clients_detected': list(set(msg.get('client_type', 'unknown') for msg in messages))
        }

# Función de conveniencia para usar desde EmailProcessor
def extract_email_history(body_html: str, body_plain: str = None) -> List[Dict]:
    """
    Función de conveniencia para extraer historial de emails
    """
    parser = EmailConversationParser()
    return parser.extract_conversation_history(body_html, body_plain)