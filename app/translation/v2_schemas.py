from typing import List, Union, Optional, Any

from pydantic import BaseModel, Field
from fastapi import HTTPException, status

from app import api_settings, api_config


class Reference(BaseModel):
    source: str = Field(...,
                        example="Aitäh abi eest!",
                        description="Reference text in the input language.")
    target: str = Field(...,
                        example="Thank you for your help!",
                        description="Translation of the reference text in the target language.")


class Term(BaseModel):
    source: str = Field(...,
                        example="nõukogu",
                        description="Term in the input language.")
    target: str = Field(...,
                        example="council",
                        description="The translation of the term in the target language that the model should use.")


class Request(BaseModel):
    text: Union[str, List[str]] = Field(...,
                                        description="Original text input. May contain multiple sentences.",
                                        example="Aitäh!")
    src: str = Field(...,
                     example="est",
                     description="Input language ISO 2-letter or 3-letter code.")
    tgt: str = Field(...,
                     example="eng",
                     description="Target language ISO 2-letter or 3-letter code.")
    domain: str = Field("general",
                        example="general",
                        description="The domain (style) of the text. This is mostly relevant for custom-made engines.")
    application: Optional[str] = Field(None,
                                       example="Documentation UI",
                                       description="Name of the application making the request. Certain application "
                                                   "names may activate specific pre- and postprocessing pipelines. "
                                                   "Otherwise used for usage statistics. If you integrate our API into "
                                                   "your application, please use a consistent application name and let "
                                                   "us know.")
    references: Optional[List[Reference]] = Field(None,
                                                  description="Reference translations that the model may use when "
                                                              "translating the input, given as pairs of a text in the "
                                                              "input language and its translation in the target "
                                                              "language. Only available for domains that support "
                                                              "references (see 'supports_references' in the "
                                                              "configuration). Providing references implies "
                                                              "'use_references: true'.")
    use_references: Optional[bool] = Field(None,
                                           example=True,
                                           description="Whether the model should use reference translations. If true "
                                                       "and no references are provided, the model gathers its own "
                                                       "references. Defaults to true if references are provided and "
                                                       "false otherwise. Only available for domains that support "
                                                       "references.")
    terminology: Optional[List[Term]] = Field(None,
                                              description="A terminology list that the model should follow when "
                                                          "translating the input: terms in the input language, each "
                                                          "with its translation in the target language. Only available "
                                                          "for domains that support terminology (see "
                                                          "'supports_terminology' in the configuration), and not "
                                                          "together with references or incremental translation.")
    incremental: Optional[bool] = Field(None,
                                        example=True,
                                        description="Translate the text incrementally, as the text so far of a stream "
                                                    "that is still growing (e.g. live speech): each request carries "
                                                    "the whole text so far, and the result is its translation so far, "
                                                    "which may revise words of the previous result. The last sentence "
                                                    "is treated as unfinished unless 'final' is true, the sentences "
                                                    "before it as complete. Only available for domains that support "
                                                    "incremental translation (see 'supports_incremental' in the "
                                                    "configuration), and not together with references or "
                                                    "terminology.")
    final: Optional[bool] = Field(None,
                                  example=False,
                                  description="With 'incremental: true', whether the text is complete, i.e. its last "
                                              "sentence is finished. Defaults to false.")

    def __init__(self, **data: Any):
        super().__init__(**data)

        length = len(self.text) if type(self.text) == str else sum([len(sent) for sent in self.text])
        if length > api_settings.max_input_length:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Field 'text' must not contain more than {api_settings.max_input_length} characters.")

        if not self.references:
            self.references = None
        elif length + sum(len(reference.source) + len(reference.target)
                          for reference in self.references) > api_settings.max_input_length:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Fields 'text' and 'references' must not contain more than {api_settings.max_input_length} "
                       f"characters in total.")

        if not self.terminology:
            self.terminology = None
        elif length + sum(len(term.source) + len(term.target)
                          for term in self.terminology) > api_settings.max_input_length:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Fields 'text' and 'terminology' must not contain more than {api_settings.max_input_length} "
                       f"characters in total.")

        try:
            self.src = api_config.language_codes[self.src]
            self.tgt = api_config.language_codes[self.tgt]
        except KeyError as e:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Unknown language {e}.")

        if self.domain not in api_config.domains.keys():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Domain '{self.domain}' not available.")
        language_pair = f"{self.src}-{self.tgt}"
        if language_pair not in api_config.domains[self.domain].languages:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Language pair '{language_pair}' not available for domain '{self.domain}'.")

        if self.use_references is None:
            self.use_references = self.references is not None
        elif not self.use_references and self.references is not None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="Field 'references' must not be provided if 'use_references' is false.")
        if self.use_references and not api_config.domains[self.domain].supports_references:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"References are not supported for domain '{self.domain}'.")

        if self.terminology is not None:
            if not api_config.domains[self.domain].supports_terminology:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    detail=f"Terminology is not supported for domain '{self.domain}'.")
            if self.use_references:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    detail="Terminology and references cannot be used together.")

        if self.incremental:
            if not api_config.domains[self.domain].supports_incremental:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    detail=f"Incremental translation is not supported for domain '{self.domain}'.")
            if self.use_references:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    detail="Incremental translation does not support references.")
            if self.terminology is not None:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    detail="Incremental translation does not support terminology.")
            if self.final is None:
                self.final = False
        elif self.final is not None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="Field 'final' must only be provided if 'incremental' is true.")


class Response(BaseModel):
    result: Union[str, List[str]] = Field(...,
                                          description="Translated text.",
                                          example="Thank you!")


class Domain(BaseModel):
    name: str = Field(...,
                      example="General",
                      description="A human-readable name of the domain")
    code: str = Field(...,
                      example="general",
                      description="A machine-readable codaname of the domain")
    languages: List[str] = Field(...,
                                 example=["est-eng", "eng-est"],
                                 description="A list of supported language pairs. Each pair is given as a hyphen-"
                                             "separated string of the source and target language 3-letter ISO codes. "
                                             "Note that for German 'ger' is used instead of 'deu'.")
    supports_references: bool = Field(False,
                                      description="Whether the domain supports the 'references' and "
                                                  "'use_references' fields.")
    supports_incremental: bool = Field(False,
                                       description="Whether the domain supports the 'incremental' and 'final' fields.")
    supports_terminology: bool = Field(False,
                                       description="Whether the domain supports the 'terminology' field.")


class Config(BaseModel):
    xml_support: bool = Field(True,
                              description="[Deprecated] A boolean value whether using XML tags in text is supported.")
    domains: List[Domain] = Field(...,
                                  description="A list of supported domains and their configurations.")
