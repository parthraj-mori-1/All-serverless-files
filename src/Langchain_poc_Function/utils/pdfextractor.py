import fitz
from collections import defaultdict
from typing import List, Dict, Tuple
from collections import Counter
import re
from utils.text_extractor_utils import *


class RobustPDFLayoutExtractor:
    """
    Handles insurance PDFs with varying structures:
    - Tables with borders
    - Tables without borders (aligned text)
    - Multi-column layouts
    - Mixed content
    """
    
    def __init__(self, min_col_gap=20, y_tolerance=5, detect_implicit_tables=True):
        """
        Args:
            min_col_gap: Minimum horizontal gap (pixels) to consider as column separator
            y_tolerance: Vertical tolerance (pixels) for grouping items on same line
            detect_implicit_tables: Whether to detect tables without borders
        """
        self.min_col_gap = min_col_gap
        self.y_tolerance = y_tolerance
        self.detect_implicit_tables = detect_implicit_tables
    
    # def extract_text_items(self, page) -> List[Dict]:
    #     """Extract all text items with position info"""
    #     blocks = page.get_text("dict")["blocks"]
    #     text_items = []
        
    #     for block in blocks:
    #         if block["type"] == 0:  # text block
    #             for line in block["lines"]:
    #                 for span in line["spans"]:
    #                     text = span["text"].strip()
    #                     if text:
    #                         text_items.append({
    #                             "text": text,
    #                             "x0": span["bbox"][0],
    #                             "y0": span["bbox"][1],
    #                             "x1": span["bbox"][2],
    #                             "y1": span["bbox"][3],
    #                             "size": span["size"],
    #                             "font": span["font"]
    #                         })
        
    #     return text_items
    
    # def group_by_lines(self, text_items: List[Dict]) -> List[List[Dict]]:
    #     """Group text items into lines (same Y position)"""
    #     if not text_items:
    #         return []
        
    #     # Sort by Y position
    #     sorted_items = sorted(text_items, key=lambda x: x["y0"])
        
    #     lines = []
    #     current_line = [sorted_items[0]]
    #     current_y = sorted_items[0]["y0"]
        
    #     for item in sorted_items[1:]:
    #         # If within tolerance, same line
    #         if abs(item["y0"] - current_y) <= self.y_tolerance:
    #             current_line.append(item)
    #         else:
    #             # Sort current line by X position
    #             current_line.sort(key=lambda x: x["x0"])
    #             lines.append(current_line)
                
    #             # Start new line
    #             current_line = [item]
    #             current_y = item["y0"]
        
    #     # Don't forget last line
    #     if current_line:
    #         current_line.sort(key=lambda x: x["x0"])
    #         lines.append(current_line)
        
    #     return lines
    
    # def detect_column_positions(self, lines: List[List[Dict]]) -> List[float]:
    #     """
    #     Detect column boundaries by analyzing X positions across all lines.
    #     Works for both explicit and implicit tables.
    #     """
    #     # Collect all X starting positions
    #     x_positions = []
    #     for line in lines:
    #         for item in line:
    #             x_positions.append(item["x0"])
        
    #     if not x_positions:
    #         return []
        
    #     # Cluster X positions to find columns
    #     x_positions.sort()
    #     columns = []
    #     current_cluster = [x_positions[0]]
        
    #     for x in x_positions[1:]:
    #         # If close to previous, same column
    #         if x - current_cluster[-1] <= 10:  # 10 pixel tolerance for column alignment
    #             current_cluster.append(x)
    #         else:
    #             # New column - save average of cluster
    #             columns.append(sum(current_cluster) / len(current_cluster))
    #             current_cluster = [x]
        
    #     # Don't forget last cluster
    #     if current_cluster:
    #         columns.append(sum(current_cluster) / len(current_cluster))
        
    #     return sorted(columns)
    
    # def is_table_region(self, lines: List[List[Dict]]) -> bool:
    #     """
    #     Determine if a region looks like a table based on:
    #     - Consistent column alignment
    #     - Multiple rows with similar structure
    #     """
    #     if len(lines) < 2:
    #         return False
        
    #     # Check if most lines have multiple items (columns)
    #     multi_item_count = sum(1 for line in lines if len(line) >= 2)
        
    #     if multi_item_count / len(lines) < 0.6:  # At least 60% should have multiple columns
    #         return False
        
    #     # Check for consistent column positions
    #     columns = self.detect_column_positions(lines)
        
    #     return len(columns) >= 2
    
    # def format_as_table(self, lines: List[List[Dict]], columns: List[float]) -> str:
    #     """Format aligned text as a table"""
    #     result = []
        
    #     # Determine column widths by finding max content in each column
    #     col_widths = [0] * len(columns)
    #     table_data = []
        
    #     for line in lines:
    #         row = [""] * len(columns)
            
    #         for item in line:
    #             # Find which column this item belongs to
    #             col_idx = 0
    #             for i, col_x in enumerate(columns):
    #                 if item["x0"] >= col_x - 10:  # 10 pixel tolerance
    #                     col_idx = i
                
    #             # Add to row (may need to concatenate if multiple items in same column)
    #             if row[col_idx]:
    #                 row[col_idx] += " " + item["text"]
    #             else:
    #                 row[col_idx] = item["text"]
            
    #         table_data.append(row)
            
    #         # Update column widths
    #         for i, cell in enumerate(row):
    #             col_widths[i] = max(col_widths[i], len(cell))
        
    #     # Format table with proper alignment
    #     result.append("┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐")
        
    #     for row_idx, row in enumerate(table_data):
    #         formatted_cells = [cell.ljust(col_widths[i]) for i, cell in enumerate(row)]
    #         result.append("│ " + " │ ".join(formatted_cells) + " │")
            
    #         # Add separator after first row (header)
    #         if row_idx == 0 and len(table_data) > 1:
    #             result.append("├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤")
        
    #     result.append("└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘")
        
    #     return "\n".join(result)
    
    # def format_as_text(self, lines: List[List[Dict]]) -> str:
    #     """Format as regular text with preserved spacing"""
    #     result = []
        
    #     for line in lines:
    #         line_text = ""
    #         prev_x1 = 0
            
    #         for item in line:
    #             gap = item["x0"] - prev_x1
                
    #             if prev_x1 > 0:
    #                 if gap > self.min_col_gap:
    #                     # Large gap - preserve spacing
    #                     spaces = min(int(gap / 8), 15)  # Cap at 15 spaces
    #                     line_text += " " * spaces
    #                 else:
    #                     line_text += " "
                
    #             line_text += item["text"]
    #             prev_x1 = item["x1"]
            
    #         result.append(line_text)
        
    #     return "\n".join(result)
    
    # def segment_into_regions(self, lines: List[List[Dict]]) -> List[Tuple[str, List[List[Dict]]]]:
    #     """
    #     Segment page into regions (table vs text).
    #     Returns list of (region_type, lines) tuples.
    #     """
    #     if not lines:
    #         return []
        
    #     regions = []
    #     current_region = []
    #     current_type = None
        
    #     # Sliding window to detect table regions
    #     window_size = 3
        
    #     i = 0
    #     while i < len(lines):
    #         # Look ahead with a window
    #         window = lines[i:min(i + window_size, len(lines))]
            
    #         if self.detect_implicit_tables and self.is_table_region(window):
    #             # Found table region
    #             if current_type == "text" and current_region:
    #                 regions.append(("text", current_region))
    #                 current_region = []
                
    #             current_type = "table"
    #             current_region.append(lines[i])
    #         else:
    #             # Regular text
    #             if current_type == "table" and current_region:
    #                 regions.append(("table", current_region))
    #                 current_region = []
                
    #             current_type = "text"
    #             current_region.append(lines[i])
            
    #         i += 1
        
    #     # Don't forget last region
    #     if current_region:
    #         regions.append((current_type, current_region))
        
    #     return regions
    
    # def extract_explicit_tables(self, page) -> List[Dict]:
    #     """Extract tables with actual borders using PyMuPDF's table detection"""
    #     try:
    #         tables = page.find_tables()
    #         extracted = []
            
    #         for table in tables.tables:
    #             table_data = table.extract()
    #             if table_data:
    #                 extracted.append({
    #                     "bbox": table.bbox,
    #                     "data": table_data
    #                 })
            
    #         return extracted
    #     except:
    #         return []
    
    # def format_explicit_table(self, table_data: List[List]) -> str:
    #     """Format explicitly detected table"""
    #     if not table_data:
    #         return ""
        
    #     # Calculate column widths
    #     col_widths = [0] * len(table_data[0])
    #     for row in table_data:
    #         for i, cell in enumerate(row):
    #             cell_text = str(cell) if cell else ""
    #             col_widths[i] = max(col_widths[i], len(cell_text))
        
    #     result = []
    #     result.append("┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐")
        
    #     for row_idx, row in enumerate(table_data):
    #         formatted_cells = [str(cell or "").ljust(col_widths[i]) for i, cell in enumerate(row)]
    #         result.append("│ " + " │ ".join(formatted_cells) + " │")
            
    #         if row_idx == 0 and len(table_data) > 1:
    #             result.append("├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤")
        
    #     result.append("└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘")
        
    #     return "\n".join(result)

    
    def extract_page(self, page, page_num: int) -> str:
        """Extract single page - simple approach, captures all content"""
        result = []
        result.append(f"\n{'='*70}")
        result.append(f"PAGE {page_num}")
        result.append(f"{'='*70}\n")
        
        # Simple extraction: just use get_text with sort=True
        # This preserves reading order and captures everything
        text = page.get_text("text", sort=True)
        result.append(text)
        
        return "\n".join(result)
    
    # def extract_page(self, page, page_num: int) -> str:
    #     """Extract single page with intelligent formatting"""
    #     result = []
    #     result.append(f"\n{'='*70}")
    #     result.append(f"PAGE {page_num}")
    #     result.append(f"{'='*70}\n")
        
    #     # Step 1: Try to detect explicit tables (with borders)
    #     explicit_tables = self.extract_explicit_tables(page)
    #     table_bboxes = [t["bbox"] for t in explicit_tables]
        
    #     # Extract explicit tables first
    #     if explicit_tables:
    #         result.append("[STRUCTURED TABLES]\n")
    #         for idx, table in enumerate(explicit_tables):
    #             result.append(f"\nTable {idx + 1}:")
    #             result.append(self.format_explicit_table(table["data"]))
    #             result.append("")
        
    #     # Step 2: Extract text items not in explicit tables
    #     text_items = self.extract_text_items(page)
        
    #     # Filter out text that's inside explicit tables
    #     filtered_items = []
    #     for item in text_items:
    #         item_rect = fitz.Rect(item["x0"], item["y0"], item["x1"], item["y1"])
    #         in_table = False
            
    #         for bbox in table_bboxes:
    #             if item_rect.intersects(bbox):
    #                 in_table = True
    #                 break
            
    #         if not in_table:
    #             filtered_items.append(item)
        
    #     # Step 3: Group into lines
    #     lines = self.group_by_lines(filtered_items)
        
    #     # Step 4: Segment into regions (table vs text)
    #     regions = self.segment_into_regions(lines)
        
    #     # Step 5: Format each region
    #     if regions:
    #         result.append("\n[CONTENT]\n")
            
    #         for region_type, region_lines in regions:
    #             if region_type == "table":
    #                 columns = self.detect_column_positions(region_lines)
    #                 result.append(self.format_as_table(region_lines, columns))
    #                 result.append("")
    #             else:
    #                 result.append(self.format_as_text(region_lines))
    #                 result.append("")
        
    #     return "\n".join(result)
    
    def extract_document(self, pdf_document, page_numbers=None, show_calibration=False) -> str:
        """Extract entire PDF document"""
        result=[] 
        if page_numbers is None:
            # Extract all pages
            pages_to_extract = range(len(pdf_document))
        else:
            # Extract only specified pages
            pages_to_extract = page_numbers
        # Step 3: Extract specified pages
        for page_idx in pages_to_extract:
            if 0 <= page_idx <= len(pdf_document):
                p = page_idx - 1
                page = pdf_document[p]
                page_text = self.extract_page(page, page_idx)  # page_num is 1-indexed for display
                result.append(page_text)
        
        return "\n".join(result)




def extract_pdf_robust(file_content, 
                        pages_required,
                       min_col_gap=20, 
                       detect_implicit_tables=True):
    """
    Main function to extract PDF with robust layout preservation
    
    Args:
        file_content: PDF file content (bytes)
        min_col_gap: Minimum pixels between columns (default: 20)
        detect_implicit_tables: Whether to detect tables without borders (default: True)
        output_file: Output filename
    """
    pdf_document = fitz.open(stream=file_content, filetype="pdf")
    valid_pages = get_valid_pages(pages_required, pdf_document)
    page_indices = [p for p in valid_pages if 0 <= p <= len(pdf_document)]
    extractor = RobustPDFLayoutExtractor(
        min_col_gap=min_col_gap,
        y_tolerance=5,
        detect_implicit_tables=detect_implicit_tables
    )
    
    extracted_text = extractor.extract_document(pdf_document, 
        page_numbers=page_indices,
        show_calibration=False)
    
    # Save to file
    # with open(output_file, "w", encoding="utf-8") as f:
    #     f.write(extracted_text)
    
    pdf_document.close()
    
    return extracted_text



def normalize_pdf_text(pdf_text):
    """
    Minimal normalization - only fix character-level spacing
    Preserves intentional spaces from sort=True
    
    Args:
        pdf_text: Extracted text from PDF
    
    Returns:
        Normalized text
    """
    lines = pdf_text.split('\n')
    normalized_lines = []
    
    for line in lines:
        # ONLY fix character-level spacing: P o l i c y -> Policy
        # Pattern: single char, space, single char, space, single char
        if re.search(r'\b\w\s+\w\s+\w', line):
            # Remove spaces between single characters only
            normalized = re.sub(r'(\w)\s+(?=\w\s|\w$)', r'\1', line)
        else:
            # Don't collapse spaces - preserve column alignment
            normalized = line
        
        normalized_lines.append(normalized.rstrip())  # Only strip right side
    
    return '\n'.join(normalized_lines)

# ============================================================================
# HEADER/FOOTER REMOVAL
# ============================================================================

# def detect_repeating_lines(text, min_occurrences=3):
#     """
#     Detect lines that appear multiple times (likely headers/footers)
    
#     Args:
#         text: Full extracted text
#         min_occurrences: Minimum times a line must appear to be considered repeating
    
#     Returns:
#         Set of repeating line patterns
#     """
#     lines = text.split('\n')
#     line_counts = Counter()
    
#     for line in lines:
#         stripped = line.strip()
#         # Only consider non-empty lines with reasonable length
#         if len(stripped) > 5 and len(stripped) < 200:
#             line_counts[stripped] += 1
    
#     # Return lines that appear at least min_occurrences times
#     repeating = {line for line, count in line_counts.items() if count >= min_occurrences}
    
#     return repeating


# def remove_headers_footers(text, repeating_patterns=None, min_occurrences=3):
#     """
#     Remove repeating headers and footers from text
    
#     Args:
#         text: Extracted text
#         repeating_patterns: Set of patterns to remove. If None, auto-detects
#         min_occurrences: Minimum occurrences for auto-detection
    
#     Returns:
#         Text with headers/footers removed
#     """
#     if repeating_patterns is None:
#         repeating_patterns = detect_repeating_lines(text, min_occurrences)
    
#     lines = text.split('\n')
#     filtered_lines = []
    
#     for line in lines:
#         stripped = line.strip()
        
#         # Check if line matches any repeating pattern
#         is_header_footer = False
        
#         # Exact match
#         if stripped in repeating_patterns:
#             is_header_footer = True
        
#         # Partial match (for patterns that might have slight variations)
#         for pattern in repeating_patterns:
#             if len(pattern) > 20:  # Only for longer patterns
#                 if pattern in stripped or stripped in pattern:
#                     is_header_footer = True
#                     break
        
#         if not is_header_footer:
#             filtered_lines.append(line)
    
#     return '\n'.join(filtered_lines)


def clean_extracted_text(text, 
                         normalize=True, 
                         remove_headers=False,
                         min_occurrences=3):
    """
    Apply all cleaning operations to extracted PDF text
    
    Args:
        text: Extracted PDF text
        normalize: Apply text normalization (fix character spacing)
        remove_headers: Remove repeating headers/footers
        remove_page_breaks: Remove page break markers
        min_occurrences: Minimum occurrences for header/footer detection
    
    Returns:
        Cleaned text
    """
    cleaned = text
    
    # Step 1: Normalize text
    if normalize:
        cleaned = normalize_pdf_text(cleaned)
    
    # Step 2: Remove headers/footers
    if remove_headers:
        cleaned = remove_headers_footers(cleaned, min_occurrences=min_occurrences)

    
    # Step 4: Clean up excessive blank lines
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    
    return cleaned.strip()