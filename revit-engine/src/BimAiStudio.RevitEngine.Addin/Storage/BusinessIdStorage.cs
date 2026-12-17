using Autodesk.Revit.DB;
using Autodesk.Revit.DB.ExtensibleStorage;

namespace BimAiStudio.RevitEngine.Addin.Storage;

public sealed record StoredMetadata(string BusinessId, string PayloadHash, string LastRunId, string ElementKind);

public static class BusinessIdStorage
{
    private static readonly Guid SchemaGuid = new("9E74B4B1-4F2C-4895-8B28-B100A1570099");
    private const string SchemaName = "BimAiStudioElementMeta";
    private const string FieldBusinessId = "BusinessId";
    private const string FieldPayloadHash = "PayloadHash";
    private const string FieldLastRunId = "LastRunId";
    private const string FieldElementKind = "ElementKind";

    public static Schema GetOrCreateSchema()
    {
        var schema = Schema.Lookup(SchemaGuid);
        if (schema is not null)
        {
            return schema;
        }

        var builder = new SchemaBuilder(SchemaGuid);
        builder.SetSchemaName(SchemaName);
        builder.SetReadAccessLevel(AccessLevel.Public);
        builder.SetWriteAccessLevel(AccessLevel.Public);
        builder.AddSimpleField(FieldBusinessId, typeof(string));
        builder.AddSimpleField(FieldPayloadHash, typeof(string));
        builder.AddSimpleField(FieldLastRunId, typeof(string));
        builder.AddSimpleField(FieldElementKind, typeof(string));
        return builder.Finish();
    }

    public static void WriteMetadata(Element element, StoredMetadata meta)
    {
        var schema = GetOrCreateSchema();
        var entity = new Entity(schema);
        entity.Set(FieldBusinessId, meta.BusinessId);
        entity.Set(FieldPayloadHash, meta.PayloadHash);
        entity.Set(FieldLastRunId, meta.LastRunId);
        entity.Set(FieldElementKind, meta.ElementKind);
        element.SetEntity(entity);

        // Also mirror business_id into Comments when available for quick visibility in Revit UI / RevitLookup
        var comments = element.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS);
        if (comments is not null && !comments.IsReadOnly)
        {
            comments.Set($"BIMAI:{meta.BusinessId}");
        }
    }

    public static StoredMetadata? ReadMetadata(Element element)
    {
        var schema = Schema.Lookup(SchemaGuid);
        if (schema is null)
        {
            return null;
        }

        var entity = element.GetEntity(schema);
        if (!entity.IsValid())
        {
            return null;
        }

        return new StoredMetadata(
            entity.Get<string>(FieldBusinessId),
            entity.Get<string>(FieldPayloadHash),
            entity.Get<string>(FieldLastRunId),
            entity.Get<string>(FieldElementKind)
        );
    }

    public static Dictionary<string, (Element Element, StoredMetadata Meta)> IndexAllManagedElements(Document doc)
    {
        var map = new Dictionary<string, (Element, StoredMetadata)>(StringComparer.Ordinal);
        var schema = Schema.Lookup(SchemaGuid);
        if (schema is null)
        {
            return map;
        }

        var collector = new FilteredElementCollector(doc)
            .WhereElementIsNotElementType()
            .WherePasses(new ExtensibleStorageFilter(SchemaGuid));

        foreach (var elem in collector)
        {
            var meta = ReadMetadata(elem);
            if (meta is not null && !string.IsNullOrEmpty(meta.BusinessId))
            {
                map[meta.BusinessId] = (elem, meta);
            }
        }
        return map;
    }
}
