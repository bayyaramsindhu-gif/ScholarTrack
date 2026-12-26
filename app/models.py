"""Request validation. The option lists are also sent to the frontend."""
import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

COURSES = ["B.Tech/B.E.", "B.Sc", "B.Com", "BA", "BCA", "BBA", "MBBS", "Diploma",
           "M.Tech", "M.Sc", "MBA", "MCA", "Other"]
CATEGORIES = ["General", "OBC", "SC", "ST", "EWS", "Prefer not to say"]
STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
          "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
          "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
          "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
          "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
          "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
          "Lakshadweep", "Puducherry"]


class Profile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False)

    full_name: str = Field(min_length=2, max_length=80)
    email: str = Field(max_length=120)
    college: str = Field(min_length=2, max_length=120)
    course: str
    year: int = Field(ge=1, le=5)
    marks_type: Literal["percentage", "cgpa"]
    marks: float = Field(ge=0, le=100)
    percentage_equivalent: Optional[float] = Field(default=None, ge=0, le=100)
    income: int = Field(ge=0, le=1_000_000_000)
    category: str
    state: str

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", value):
            raise ValueError("Enter a valid email address")
        return value.lower()

    @field_validator("course", "category", "state")
    @classmethod
    def known_option(cls, value, info):
        options = {"course": COURSES, "category": CATEGORIES, "state": STATES}[info.field_name]
        if value not in options:
            raise ValueError("Choose one of the listed options")
        return value

    @model_validator(mode="after")
    def marks_match_type(self):
        if self.marks_type == "cgpa" and self.marks > 10:
            raise ValueError("CGPA must be between 0 and 10")
        if self.marks_type == "percentage":
            self.percentage_equivalent = None
        return self


class Registration(Profile):
    password: str = Field(min_length=8, max_length=72)


class Login(BaseModel):
    email: str = Field(max_length=120)
    password: str = Field(max_length=72)


class DocumentTick(BaseModel):
    completed: bool


class ApplicationUpdate(BaseModel):
    submitted: Optional[bool] = None
    college_verified: Optional[bool] = None
