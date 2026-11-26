import uuid
from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, model_validator, ConfigDict

class Command(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True,extra='forbid')
    command_id:uuid.UUID

class Upload(Command):
    title:str=Field(min_length=3,max_length=200)
    description:str=Field(default='',max_length=4000)
    category_id:uuid.UUID
    entity_type:str=Field(max_length=40)
    entity_id:uuid.UUID
    classification:Literal['standard','restricted']='standard'
    shared:bool=False
    issued_on:date|None=None
    expires_on:date|None=None
    reference:str=Field(default='',max_length=160)
    note:str=Field(min_length=3,max_length=2000)
    @model_validator(mode='after')
    def dates(self):
        if self.issued_on and self.expires_on and self.expires_on<self.issued_on:raise ValueError('Expiry must be on or after issue date.')
        if self.classification=='restricted' and self.shared:raise ValueError('Restricted documents cannot be shared externally.')
        return self

class VersionUpload(Command):
    version:int=Field(ge=1)
    issued_on:date|None=None
    expires_on:date|None=None
    reference:str=Field(default='',max_length=160)
    note:str=Field(min_length=3,max_length=2000)
    @model_validator(mode='after')
    def dates(self):
        if self.issued_on and self.expires_on and self.expires_on<self.issued_on:raise ValueError('Expiry must be on or after issue date.')
        return self

class Metadata(Command):
    version:int=Field(ge=1)
    title:str=Field(min_length=3,max_length=200)
    description:str=Field(default='',max_length=4000)
    category_id:uuid.UUID
    classification:Literal['standard','restricted']
    shared:bool
    is_active:bool
    note:str=Field(min_length=3,max_length=2000)

class CategoryInput(Command):
    version:int|None=None
    code:str=Field(min_length=2,max_length=50,pattern=r'^[A-Z][A-Z0-9_]+$')
    name:str=Field(min_length=3,max_length=150)
    requires_expiry:bool=False
    is_active:bool=True
