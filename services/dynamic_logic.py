"""
Dynamic Logic Service
The critical logic that converts SQL Schema rows into runtime Pydantic models for LLM operations.
Handles dynamic metadata extraction and query routing based on project-specific schemas.
"""

import json
import random
import time
from typing import Dict, Any, List, Optional, Type
from pydantic import BaseModel, Field, create_model
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from app.core.config import settings
from app.models.project import Project
from app.models.schema_definition import SchemaField, FieldType


class DynamicSchemaService:
    """
    Service for dynamic schema-based LLM operations.
    Converts database schema definitions to runtime Pydantic models
    and uses them for metadata extraction and query routing.
    """
    
    def __init__(self):
        """Initialize the LLM for metadata extraction and query routing."""
        if not settings.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not set. Please configure it in .env")
        
        self.llm = ChatGroq(
            api_key=settings.GROQ_API_KEY,
            model=settings.GROQ_MODEL,
            temperature=0,  # Deterministic output
            max_tokens=500  # Limit response length to force JSON
        )
        self.parser = JsonOutputParser()
    
    def generate_domain_context(self, project_name: str, description: Optional[str] = None) -> str:
        """
        Generate domain context description for a project using LLM.
        
        Args:
            project_name: Name of the project
            description: Optional description of the project
            
        Returns:
            Generated domain context string
        """
        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a Domain Analysis Expert. 
Given a project name and optional description, generate a concise, informative domain context 
that will help AI systems understand what kind of documents and data this project will contain.

The domain context should:
- Be 1-2 sentences
- Clearly describe the domain/field (e.g., "Healthcare patient records", "E-commerce product catalog")
- Mention the types of documents or data expected
- Be specific enough to guide AI metadata extraction

Return ONLY the domain context text, no explanations or markdown."""),
            ("human", """Project Name: {project_name}
Description: {description}

Generate a domain context for this project.""")
        ])
        
        chain = prompt | self.llm
        
        try:
            description_text = description or "No description provided"
            result = chain.invoke({
                "project_name": project_name,
                "description": description_text
            })
            
            # Extract text from LangChain response
            domain_context = result.content.strip() if hasattr(result, 'content') else str(result).strip()
            
            # Fallback if result is empty
            if not domain_context:
                domain_context = f"{project_name} document collection with structured metadata"
            
            return domain_context
            
        except Exception as e:
            print(f"⚠️ Domain context generation failed: {e}")
            # Fallback
            return f"{project_name} document collection with structured metadata for search and analysis"
    
    @staticmethod
    def schema_to_pydantic(schema_fields: List[SchemaField]) -> Type[BaseModel]:
        """
        Dynamically create a Pydantic model from schema field definitions.
        This is the "magic" that makes the system truly universal.
        
        Args:
            schema_fields: List of SchemaField objects from the database
            
        Returns:
            A dynamically generated Pydantic model class
        """
        # Map field types to Python types
        type_mapping = {
            FieldType.STRING.value: (Optional[str], None),
            FieldType.INTEGER.value: (Optional[int], None),
            FieldType.FLOAT.value: (Optional[float], None),
            FieldType.BOOLEAN.value: (Optional[bool], None),
            FieldType.LIST_STRING.value: (Optional[List[str]], None),
            FieldType.DATE.value: (Optional[str], None),
        }
        
        # Build field definitions for Pydantic
        field_definitions = {}
        for field in schema_fields:
            python_type, default = type_mapping.get(
                field.field_type, 
                (Optional[str], None)
            )
            field_definitions[field.field_name] = (
                python_type,
                Field(default=default, description=field.description)
            )
        
        # Create the dynamic model
        DynamicModel = create_model(
            "DynamicExtractedMetadata",
            **field_definitions
        )
        
        return DynamicModel
    
    @staticmethod
    def schema_to_llm_format(project: Project) -> dict:
        """
        Convert project schema to the format expected by LLM prompts.
        
        Args:
            project: Project with loaded schema_fields relationship
            
        Returns:
            Dictionary with domain and fields for LLM context
        """
        return {
            "domain": project.domain_description or project.name,
            "fields": [
                {
                    "name": field.field_name,
                    "type": field.field_type,
                    "desc": field.description,
                    "required": field.is_required
                }
                for field in project.schema_fields
            ]
        }
    
    def extract_metadata(self, text: str, project: Project) -> Dict[str, Any]:
        """
        The 'Miner': Extract structured metadata from text using project schema.
        
        Args:
            text: Raw text to extract metadata from
            project: Project with schema definition
            
        Returns:
            Dictionary of extracted metadata, sanitized for Pinecone
        """
        schema = self.schema_to_llm_format(project)
        
        if not schema["fields"]:
            return {}
        
        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a Data Enrichment Expert for the "{domain}" domain.
Extract metadata from the text based on this schema:

{schema}

CRITICAL RULES:
- Return ONLY valid JSON with the extracted values.
- ONLY extract fields defined in the schema.
- Do NOT return the schema definition itself.
- Use null for fields that cannot be determined from the text.
- For list fields, return an array of strings.
- For integer/float fields, return numbers (not strings).
- For boolean fields, return true/false.
- For date fields, return ISO format strings (YYYY-MM-DD).
"""),
            ("human", "{text}")
        ])
        
        chain = prompt | self.llm | self.parser
        
        try:
            raw_result = chain.invoke({
                "domain": schema["domain"],
                "text": text, 
                "schema": json.dumps(schema["fields"], indent=2)
            })
            
            # Sanitize for Pinecone compatibility
            return self._sanitize_metadata(raw_result, schema["fields"])
            
        except Exception as e:
            print(f"⚠️ Metadata extraction failed: {e}")
            return {}
    
    def generate_search_filter(
        self, 
        user_query: str, 
        project: Project
    ) -> Dict[str, Any]:
        """
        The 'Router': Translate natural language query into Pinecone filter.
        
        Args:
            user_query: User's natural language search query
            project: Project with schema definition
            
        Returns:
            Dictionary with 'filter' and 'search_query' keys
        """
        schema = self.schema_to_llm_format(project)
        
        if not schema["fields"]:
            return {"filter": {}, "search_query": user_query}
        
        # Build field descriptions for the prompt (include type info)
        field_descriptions = "\n".join([
            f"- {f['name']} ({f['type']}): {f['desc']}"
            for f in schema["fields"]
        ])
        
        # Build field type mapping for list fields
        list_fields = [f['name'] for f in schema["fields"] if 'list' in f['type'].lower()]
        list_fields_str = ", ".join(list_fields) if list_fields else "none"
        
        # Get list of valid field names for strict validation
        valid_field_names = [f['name'] for f in schema["fields"]]
        valid_fields_str = ", ".join(valid_field_names) if valid_field_names else "none"
        
        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a JSON API. You ONLY output valid JSON. No text, no explanations, no markdown, no tables.

Your task: Convert this query into a JSON object with "filter" and "search_query" keys.

CRITICAL: You MUST ONLY use these exact field names in your filter:
{valid_field_names}

Schema fields available:
{field_descriptions}

Pinecone operators: $eq, $ne, $gt, $gte, $lt, $lte, $in, $nin

Output format (JSON only):
{{
  "filter": {{}},
  "search_query": ""
}}

Rules:
- Extract logical constraints to "filter" (nationality, dates, locations, genres)
- Put semantic terms in "search_query"
- Use $in for lists: {{"cities": {{"$in": ["London"]}}}}
- Use $gt for "after": {{"birth_year": {{"$gt": 1900}}}}
- Use $in for "or": {{"genre": {{"$in": ["poet", "novelist"]}}}}
- CRITICAL: For list fields (list[string]), Pinecone $nin has limitations
- List fields in schema: {list_fields}
- IMPORTANT: For "other than X" queries on list fields, DO NOT use $nin in filter
- Reason: Pinecone $nin excludes lists containing X even if other values exist (e.g., ["Pakistan", "UK"] is excluded by $nin: ["Pakistan"])
- SOLUTION: For "other than" queries on list fields, put the constraint in search_query, not filter
- For string fields with "not": use $ne: {{"nationality": {{"$ne": "Pakistani"}}}}
- NEVER invent field names. If a field doesn't exist in the schema, put that constraint in "search_query" instead
- If query mentions something not in schema, ignore it for filter and use semantic search only

Example 1:
Input: "Pakistani poets in London born after 1900"
Schema has: nationality (string), genre (string), cities (list[string]), birth_year (integer)
Output: {{"filter": {{"nationality": "Pakistani", "genre": {{"$in": ["poet"]}}, "cities": {{"$in": ["London"]}}, "birth_year": {{"$gt": 1900}}}}, "search_query": "poets"}}

Example 2:
Input: "sad poets"
Output: {{"filter": {{}}, "search_query": "sad poets"}}

Example 3:
Input: "poets in countries other than Pakistan"
Schema has: countries_associated (list[string]), genre (string)
Output: {{"filter": {{"countries_associated": {{"$nin": ["Pakistan"]}}, "genre": {{"$in": ["poet"]}}}}, "search_query": "poets"}}

Example 4:
Input: "Pakistani poets who have lived in countries other than Pakistan"
Schema has: nationality (string), countries_associated (list[string]), genre (string)
IMPORTANT: For "countries other than X", if the field is a list, use $in to check for common other countries (UK, India, US, etc.) 
OR put the constraint in search_query since Pinecone $nin excludes lists containing X even if other countries exist.
Output: {{"filter": {{"nationality": "Pakistani", "genre": {{"$in": ["poet"]}}}}, "search_query": "Pakistani poets who lived in countries other than Pakistan"}}

CRITICAL: Output ONLY the JSON object. No other text. Only use fields from the schema list above."""),
            ("human", "Query: {user_query}\n\nValid field names: {valid_field_names}\n\nOutput JSON:")
        ])
        
        # Use lower temperature and add JSON parser to force JSON output
        from langchain_core.output_parsers import JsonOutputParser
        
        chain = prompt | self.llm | JsonOutputParser()
        
        try:
            # Get parsed response (should be dict already)
            result = chain.invoke({
                "user_query": user_query,
                "field_descriptions": field_descriptions,
                "valid_field_names": valid_fields_str,
                "list_fields": list_fields_str
            })
            
            # Validate structure
            if not isinstance(result, dict):
                raise ValueError("Response is not a dictionary")
            
            # Ensure we have the required keys
            filter_dict = result.get("filter", {})
            search_query = result.get("search_query", user_query)
            
            # CRITICAL: Validate and filter out non-existent fields
            valid_field_names = [f['name'] for f in schema["fields"]]
            # Get field types for smart filter adjustment
            field_types = {f['name']: f['type'] for f in schema["fields"]}
            validated_filter = {}
            
            for field_name, field_value in filter_dict.items():
                if field_name not in valid_field_names:
                    print(f"⚠️ Filter validation: Removed non-existent field '{field_name}'. Valid fields: {valid_field_names}")
                    continue
                
                # Special handling for list fields with $nin (not in)
                # Pinecone's $nin excludes lists that contain the value, even if other values exist
                # For "countries other than X", this is too restrictive - we want lists that contain OTHER countries
                # Solution: Remove $nin for list fields and let semantic search handle it
                if isinstance(field_value, dict) and "$nin" in field_value:
                    field_type = field_types.get(field_name, "")
                    if "list" in field_type.lower():
                        # For list fields, $nin is too restrictive for "other than" queries
                        # The document ["Pakistan", "UK"] should match "countries other than Pakistan"
                        # but $nin excludes it. Move to semantic search.
                        excluded_values = field_value["$nin"]
                        print(f"⚠️ Filter adjustment: Removing $nin constraint for list field '{field_name}' (Pinecone limitation). Using semantic search for 'other than {', '.join(excluded_values)}'")
                        # Don't add this filter - let semantic search handle it
                        # The semantic query already contains the intent
                        continue
                
                validated_filter[field_name] = field_value
            
            return {
                "filter": validated_filter if isinstance(validated_filter, dict) else {},
                "search_query": search_query if isinstance(search_query, str) else user_query
            }
            
        except Exception as e:
            print(f"⚠️ Query routing failed: {e}")
            # Fallback: try manual JSON extraction
            try:
                response = (prompt | self.llm).invoke({
                    "user_query": user_query,
                    "field_descriptions": field_descriptions,
                    "valid_field_names": valid_fields_str,
                    "list_fields": list_fields_str
                })
                content = response.content if hasattr(response, 'content') else str(response)
                
                # Extract JSON using regex
                import re
                # Find JSON object
                json_pattern = r'\{(?:[^{}]|(?:\{[^{}]*\}))*"filter"(?:[^{}]|(?:\{[^{}]*\}))*"search_query"(?:[^{}]|(?:\{[^{}]*\}))*\}'
                json_match = re.search(json_pattern, content, re.DOTALL)
                
                if json_match:
                    json_str = json_match.group(0)
                    # Clean up
                    json_str = re.sub(r'```json\s*', '', json_str)
                    json_str = re.sub(r'```\s*', '', json_str)
                    json_str = json_str.strip()
                    
                    result = json.loads(json_str)
                    return {
                        "filter": result.get("filter", {}),
                        "search_query": result.get("search_query", user_query)
                    }
            except:
                pass
            
            print(f"   Falling back to semantic-only search")
            return {"filter": {}, "search_query": user_query}
    
    def _sanitize_metadata(
        self, 
        raw_metadata: Dict[str, Any], 
        schema_fields: List[dict]
    ) -> Dict[str, Any]:
        """
        Sanitize extracted metadata for Pinecone compatibility.
        Pinecone only accepts: str, int, float, bool, list[str]
        
        Args:
            raw_metadata: Raw metadata from LLM
            schema_fields: Schema field definitions
            
        Returns:
            Sanitized metadata dictionary
        """
        valid_field_names = {f["name"] for f in schema_fields}
        clean_metadata = {}
        
        for key, value in raw_metadata.items():
            # Skip fields not in schema
            if key not in valid_field_names:
                continue
            
            # Skip None/null values (Pinecone rejects them)
            if value is None:
                continue
            
            # Handle different value types
            if isinstance(value, list):
                # Convert all list items to strings
                clean_metadata[key] = [str(v) for v in value if v is not None]
            elif isinstance(value, (str, int, float, bool)):
                clean_metadata[key] = value
            elif isinstance(value, dict):
                # Skip nested objects (not supported by Pinecone)
                continue
            else:
                # Convert unknown types to string
                clean_metadata[key] = str(value)
        
        return clean_metadata


# Singleton instance
_schema_service: Optional[DynamicSchemaService] = None


def get_schema_service() -> DynamicSchemaService:
    """Get or create the schema service singleton."""
    global _schema_service
    if _schema_service is None:
        _schema_service = DynamicSchemaService()
    return _schema_service

