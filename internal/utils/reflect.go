package utils

import "reflect"

// SetBoolField sets a bool (or *bool) field by name on a struct pointer, if it exists.
// It returns false when the field is missing, so callers can continue without it.
func SetBoolField(ptr any, name string, val bool) bool {
	v := reflect.ValueOf(ptr)
	if v.Kind() != reflect.Ptr || v.IsNil() || v.Elem().Kind() != reflect.Struct {
		return false
	}

	f := v.Elem().FieldByName(name)
	if !f.IsValid() || !f.CanSet() {
		return false
	}

	switch {
	case f.Kind() == reflect.Bool:
		f.SetBool(val)
		return true
	case f.Kind() == reflect.Ptr && f.Type().Elem().Kind() == reflect.Bool:
		b := reflect.New(f.Type().Elem())
		b.Elem().SetBool(val)
		f.Set(b)
		return true
	}
	return false
}
