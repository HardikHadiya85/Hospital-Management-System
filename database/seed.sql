-- Hospital Management System (HMS) — Reference Seed Data
-- Note: User accounts are seeded via database/init_db.py with runtime bcrypt hashes.

INSERT IGNORE INTO departments (name, description, is_active) VALUES
    ('General Medicine', 'Primary care, acute illness evaluation, and chronic disease management.', TRUE),
    ('Cardiology', 'Heart and vascular diagnostics, preventive care, and interventional consultations.', TRUE),
    ('Pediatrics', 'Infant, child, and adolescent outpatient and preventive care.', TRUE),
    ('Orthopedics', 'Musculoskeletal injuries, joint care, and rehabilitation.', TRUE),
    ('Dermatology', 'Skin, hair, and nail diagnostics and treatments.', TRUE);

INSERT IGNORE INTO medicines (
    sku, name, generic_name, category, manufacturer, dosage_form,
    unit_price, stock_quantity, reorder_level, batch_number, expiry_date, is_active
) VALUES
    ('MED-PARA-500', 'Paracetamol 500mg', 'Acetaminophen', 'Analgesic', 'CarePharm Labs', 'Tablet', 1.50, 450, 100, 'BATCH-2026-01', '2028-06-30', TRUE),
    ('MED-AMOX-500', 'Amoxicillin 500mg', 'Amoxicillin', 'Antibiotic', 'MedCore Pharma', 'Capsule', 4.25, 220, 60, 'BATCH-2026-02', '2027-11-30', TRUE),
    ('MED-ATOR-20', 'Atorvastatin 20mg', 'Atorvastatin', 'Cardiovascular', 'HeartWell Inc', 'Tablet', 6.80, 180, 50, 'BATCH-2026-03', '2028-03-15', TRUE),
    ('MED-CETI-10', 'Cetirizine 10mg', 'Cetirizine HCl', 'Antihistamine', 'CarePharm Labs', 'Tablet', 2.00, 35, 50, 'BATCH-2026-04', '2027-08-31', TRUE),
    ('MED-OMEP-20', 'Omeprazole 20mg', 'Omeprazole', 'Gastrointestinal', 'DigestHealth', 'Capsule', 3.40, 300, 75, 'BATCH-2026-05', '2028-01-20', TRUE);
