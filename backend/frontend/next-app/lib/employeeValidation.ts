export type EmployeeDraft = {
  name: string;
  role: string;
  customRole: string;
  instructions: string;
  language: string;
  voice: string;
};

export type EmployeeFieldsDraft = Omit<EmployeeDraft, "customRole">;

export function validateEmployeeFields(draft: EmployeeFieldsDraft): Record<string, string> {
  const role = draft.role.trim();
  const errors: Record<string, string> = {};

  if (!draft.name.trim()) errors.name = "Enter a name for your employee.";
  if (!role) errors.role = "Choose or enter a business role.";
  if (!draft.instructions.trim()) {
    errors.instructions = "Describe what this employee should do.";
  }
  if (!draft.language) errors.language = "Choose a language.";
  if (!draft.voice) errors.voice = "Choose a voice.";
  if (draft.name.trim().length > 80) errors.name = "Use 80 characters or fewer.";
  if (role.length > 100) errors.role = "Use 100 characters or fewer for the role.";
  if (draft.instructions.trim().length > 5000) {
    errors.instructions = "Use 5,000 characters or fewer.";
  }

  return errors;
}

export function validateEmployeeDraft(draft: EmployeeDraft): Record<string, string> {
  const role = draft.role === "Custom role" ? draft.customRole : draft.role;
  return validateEmployeeFields({ ...draft, role });
}
