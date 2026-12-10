load_package project
project_open -revision cxltyp2_ed cxltyp2_ed
puts "WPPP_FITTER_SEED=[get_global_assignment -name SEED]"
project_close -dont_export_assignments
