#!/usr/bin/env perl 

# Query by list of gene names on text tables.
#
# For Wen, sort of for Chris.  2015 07 30
#
# Don't need to read file to tempfile, just to variable.  2015 12 17
#
# Changed to ftp://caltech.wormbase.org/pub/wormbase/simpleMine/ instead
# of athena for Wen.  Now has dead/live gene status.  2016 05 20
#
# Changed output to be downloadable text file for Chris.  2016 05 20
#
# Change default from blank to 'N.A.' for Concise Description fields. For Wen.  2016 06 03
#
# Changed source of files from ftp to local files in wen's directory.  2016 06 09
#
# Names can map to multiple genes (e.g. A0A0M6VD87), now display all matching WBGenes.  2016 06 15
#
# Individual columns in WBGeneName.csv can have multiple comma-separated names, account for that.  2016 08 04
#
# Had an extra tab in the output, shifting things over.  Also option to download vs html.  2016 08 30
#
# Fixed some formatting with 'not found' having extra row, and entered names with multiple 
# geneIds having their geneData not cleared between geneIds.  2016 10 04
#
# Allow toggling of most columns to show or not show.  2016 04 06
#
# Was skipping first column from files because it just had the WBGene, now using it as a valid data column.  2017 06 16
#
# Wen added a new reference file, GeneReference.csv
# queryListCelegansFile to query from a list of all C elegans genes for Wen.  2017 10 09
#
# 'Set All Checkboxes' checkbox sets state of all checkboxes to match this checkbox, for Chris.
# Concise Description is now an optional set of data, for Chris.  2017 10 11
#
# 
# Get all .csv files for Wen.  2018 02 26
#
# If a user input maps to multiple genes, say multiple entries, and put the entries at the end,
# to allow the output format to match the user input.  2018 03 09
#
# Concise description removed for Wen and Ranjana.  2018 10 02
#
# Coverted for agr use.  2019 10 01
#
# Make search species dependent, public names now work.  2019 10 04
#
# Some cosmetic updates, including AGR look.  2020 04 17
#
# some fly genes have the same name if it's case insensitive
# FB:FBgn0260632  dl      FB
# FB:FBgn0000463  Dl      FB
# Added a toggle to make switch case sensitivity.
# 
# Some fly genes have greek letters, : or even '
# FB:FBgn0025724  β'COP   FB
# FB:FBgn0019660  lncRNA:roX2     FB
# FB:FBgn0003885  αTub84D FB
# So no longer stripping out characters.  
#
# Wen changed the source of GeneName.csv to have ID followed by multiple synonyms.  Also added a
# new source which is a MIX of all species.  2020 04 27
#
# Added version info based on 'version' file.  2020 05 01
#
# GeneName.csv now has synonyms column with | separated data.  
# Using category_headers instead of headers.  2020 10 21
# 
# Can now queryListBySpecies() to show all genes in a species set.  2020 11 18
#
# Added XBXL and XBXT for Wen.  2022 11 16
#
# After dockerizing on 2023 02 22, the form post needed the full path to the cgi and didn't work
# without it.  Now it doesn't work with it, so putting it back.  2023 09 14
#
# Download static logo image and refer to it based on  ENV{THIS_HOST_AS_BASE_URL}
# plus relative path, so it works on prod and dev.  2024 02 29
#
# Keep in memory only the entered names and the lines of the genes they map to, instead of all
# the data of the species.  An 'Any species' query took over 5 GB and hung the server.  2026 12 21

# http://tazendra.caltech.edu/~azurebrd/cgi-bin/forms/agr_simplemine.cgi

# sample
# B0213.1
# zxcv
# B0524.7
# B0564.1
# B0213.1
# let-60
# abc-1


use Jex;			# untaint, getHtmlVar, cshlNew, getPgDate
use strict;
use diagnostics;
use CGI;
use LWP::UserAgent;		# for variation_nameserver file
use LWP::Simple;		# for simple gets
use DBI;
use Tie::IxHash;
use Fcntl qw(:flock);		# for the large query slots

use Dotenv -load => '/usr/lib/.env';

my $dbh = DBI->connect ( "dbi:Pg:dbname=$ENV{PSQL_DATABASE};host=$ENV{PSQL_HOST};port=$ENV{PSQL_PORT}", "$ENV{PSQL_USERNAME}", "$ENV{PSQL_PASSWORD}") or die "Cannot connect to database!\n";
# my $dbh = DBI->connect ( "dbi:Pg:dbname=testdb", "", "") or die "Cannot connect to database!\n"; 
my $result;

my $ua = new LWP::UserAgent;


my $query = new CGI;
my $host = $query->remote_host();		# get ip address

my $htmltitle = 'Simple Mine';

# my $base_url = 'http://athena.caltech.edu/fragmine/';	# replaced with ftp 2016 06 03
# my $base_url = 'ftp://caltech.wormbase.org/pub/wormbase/simpleMine/';	# replaced with local files 2016 06 09
# my $files_path = '/home/acedb/wen/simplemine/sourceFile/';
# my $files_path_base = '/home/acedb/wen/agrSimpleMine/sourceFile/';
my $files_path_base = $ENV{CALTECH_CURATION_FILES_INTERNAL_PATH} . '/pub/wen/agrSimpleMine/sourceFile/';

# my (@filesfull) = <${files_path}/*.csv>;		# get all .csv files for Wen.  2018 02 26
# my @files; foreach my $file (sort @filesfull) { $file =~ s/$files_path\///; push @files, $file; }
# my @files = qw( WBGeneName.csv RNAiAllelePheno.csv GeneTissueLifeStage.csv GeneDiseaseHumanOrtholog.csv GeneReference.csv GeneAllele.csv );

# At most $heavySlots large queries (more than $heavyNames names, e.g. 'all genes in this species')
# run at once.  Another one waits up to $slotWaitSeconds seconds for a free slot, then gets a
# 'busy' page.  'All genes' for 'Any species' takes over 1 GB, so several at once could run the
# server out of memory.  2026 12 21
my $heavyNames      = 20000;
my $heavySlots      = 2;
my $slotWaitSeconds = 30;
my $slotHandle;					# the lock held on a slot, released when the script exits

&process();                     # see if anything clicked

sub process {                   # see if anything clicked
  my $action;                   # what user clicked
  unless ($action = $query->param('action')) { $action = 'none'; }

  if ($action eq 'query list') {                     &queryListTextarea(); }
    elsif ($action eq 'query uploaded file') {       &queryListUploadedFile(); }
    elsif ($action eq 'all genes in this species') { &queryListBySpecies(); }
    else { &frontPage(); }
}

sub queryListTextarea {
  my ($var, $geneInput)   = &getHtmlVar($query, 'geneInput');
  &queryList($geneInput);
} # sub queryListTextarea

sub queryListUploadedFile {
  my $upload_filehandle = $query->upload("geneNamesFile");
  my $geneInput = '';
  while ( <$upload_filehandle> ) { $geneInput .= $_; }	# add directly to variable, no need for temp file
#   my $date = &getSimpleSecDate() + rand();		# probabilistically unique file
#   my $tempfile = '/tmp/fraqmine_upload_' . $date;	# temporary file location
#   open ( UPLOADFILE, ">$tempfile" ) or die "Cannot create $tempfile : $!";
#   binmode UPLOADFILE;
#   while ( <$upload_filehandle> ) { print UPLOADFILE; }
#   close UPLOADFILE or die "Cannot close $tempfile : $!";
#   $/ = undef;
#   open (IN, "$tempfile") or die "Cannot open $tempfile : $!";
#   my $geneInput = <IN>;
#   close (IN) or die "Cannot close $tempfile : $!";
#   $/ = "\n";
#   if (-e $tempfile) { unlink($tempfile); }		# remove tempfile
  &queryList($geneInput);
} # sub queryListUploadedFile

sub queryListBySpecies {
  (my $var, my $species)              = &getHtmlVar($query, 'species');
  my $infile = $files_path_base . $species . '/GeneName.csv';
  my $geneInput = '';
  open (IN, "$infile") or die "Cannot open $infile : $!";
  my $fileHeader = <IN>;
  while (my $line = <IN>) {
    chomp $line;
    my (@line) = split/\t/, $line;
    $geneInput .= "$line[0]\n";
  }
  close (IN) or die "Cannot close $infile : $!";
  &queryList($geneInput);
} # sub queryListBySpecies


# sub queryListCelegansFile {				# Human doesn't have a Celegans file
#   my $infile = $files_path . 'AllCelegansGenes.txt';
#   $/ = undef;
#   open (IN, "$infile") or die "Cannot open $infile : $!";
#   my $geneInput = <IN>;
#   close (IN) or die "Cannot close $infile : $!";
#   $/ = "\n";
#   &queryList($geneInput);
# } # sub queryListUploadedFile

sub populateConcise {
  my ($dataMapHashref)    = @_;
  my %dataMap             = %$dataMapHashref;
  my $file                = 'Concise';
  $dataMap{$file}{header} = qq(Description Type\tDescription Text);
  $dataMap{$file}{count}  = 2;
  my $result = $dbh->prepare( "SELECT con_wbgene.con_wbgene, con_desctype.con_desctype, con_desctext.con_desctext FROM con_desctext, con_desctype, con_wbgene WHERE con_wbgene.joinkey = con_desctype.joinkey AND con_wbgene.joinkey = con_desctext.joinkey AND con_wbgene.joinkey NOT IN (SELECT joinkey FROM con_nodump WHERE con_nodump = 'NO DUMP');" );
  $result->execute();
  my %concise;
  while (my @row = $result->fetchrow()) {
    my $wbgene   = $row[0];
    my $desctype = $row[1];
    my $desctext = $row[2];
    if ($desctext =~ m/\n/) { $desctext =~ s/\n/ /g; }
    $concise{$wbgene}{$desctype} = $desctext;	# only look at concise or automated, only display one, prioritizing concise
  }
  foreach my $wbgene (sort keys %concise) {
    if ($concise{$wbgene}{Concise_description}) {
#         push @{ $dataMap{$wbgene} }, qq($wbgene\tConcise_description\t$concise{$wbgene}{Concise_description});
        $dataMap{$file}{$wbgene} = qq(Concise_description\t$concise{$wbgene}{Concise_description}); }
      elsif ($concise{$wbgene}{Automated_description}) {
#         push @{ $dataMap{$wbgene} }, qq($wbgene\tAutomated_description\t$concise{$wbgene}{Automated_description});
        $dataMap{$file}{$wbgene} = qq(Automated_description\t$concise{$wbgene}{Automated_description}); } }
  return \%dataMap;
} # sub populateConcise


# Reads only what one query needs: GeneName.csv is read line by line and only the entered names
# are kept in %geneNameToId, then each .csv file is read line by line and only the lines of the
# genes those names map to are kept, as text.  It used to load every column of every gene of
# the species into memory for each query, which took over 5 GB for 'Any species' and ran the
# server out of memory.  2026 12 21
sub populateFromFilesystem {
  my ($species, $caseSensitiveToggle, $wantedNamesHref) = @_;
  my $files_path = $files_path_base . $species . '/';
  my (@filesfull) = <${files_path}*.csv>;		# get all .csv files for Wen.  2018 02 26
  my @files; foreach my $file (sort @filesfull) { $file =~ s/$files_path//; push @files, $file; }
  my $errMessage;
  my %geneNameToId;
  my %wantedGenes;
  foreach my $file (@files) {				# map the entered names to gene IDs
    next unless ($file eq 'GeneName.csv');
    my $filepath = $files_path . $file;
    open (IN, "<:encoding(UTF-8)", $filepath) or die "Cannot open $filepath : $!";	# account for utf-8 characters in source  2025 09 02
    my $fileHeader = <IN>;
    while (my $line = <IN>) {
      chomp $line;
      my ($wbgene, @rest) = split/\t/, $line;
      my $lcwbgene = lc($wbgene);
      foreach my $namefield (@rest) {
        my @pubname = ();
        if ($namefield =~ m/\|/) { (@pubname) = split/\|/, $namefield; }
          else { push @pubname, $namefield; }
        foreach my $pubname (@pubname) {
          if ($pubname =~ m/<[^>]*>/) { $pubname =~ s/<[^>]*>//g; }
          $pubname =~ s/^\s+//g;
          $pubname =~ s/\s+$//g;
          my $lcpubname = lc($pubname);
          if ($caseSensitiveToggle eq 'caseSensitive') {
            $lcwbgene = $wbgene; $lcpubname = $pubname; }
          if ($wantedNamesHref->{$lcwbgene}) {
            $geneNameToId{$species}{$lcwbgene}{$wbgene}++;
            $wantedGenes{$wbgene}++; }
          if ($wantedNamesHref->{$lcpubname}) {
            $geneNameToId{$species}{$lcpubname}{$wbgene}++;
            $wantedGenes{$wbgene}++; } } }
    } # while (my $line = <IN>)
    close (IN) or die "Cannot close $filepath : $!";
  } # foreach my $file (@files)

  my @fileColumns;					# header columns of each file, by position in @files
  my %geneRows;						# gene ID to "fileIndex\tline\n" for each of its lines, in the order they were read
  foreach my $fileIndex (0 .. $#files) {
    my $filepath = $files_path . $files[$fileIndex];
    open (IN, "<:encoding(UTF-8)", $filepath) or die "Cannot open $filepath : $!";	# account for utf-8 characters in source  2025 09 02
    my $header = <IN>;
    if (defined $header) {				# to keep first column as data from files
      chomp $header;
      $fileColumns[$fileIndex] = [ split/\t/, $header ]; }
    while (my $line = <IN>) {
      chomp $line;
      my ($wbgene) = split/\t/, $line;
      next unless (defined $wbgene);
      next unless ($wantedGenes{$wbgene});
      $geneRows{$wbgene} .= qq($fileIndex\t$line\n);
    } # while (my $line = <IN>)
    close (IN) or die "Cannot close $filepath : $!";
  } # foreach my $fileIndex (0 .. $#files)
  return ($errMessage, \%geneRows, \@fileColumns, \%geneNameToId);
} # sub populateFromFilesystem

sub geneValues {			# column to value for one gene, from its lines in the order they were read, so a later file overrides an earlier one
  my ($geneRows, $fileColumnsAref) = @_;
  my %values;
  return \%values unless (defined $geneRows);
  foreach my $row (split/\n/, $geneRows) {
    my ($fileIndex, $line) = split/\t/, $row, 2;
    my @columns = @{ $fileColumnsAref->[$fileIndex] };
    my (@data) = split/\t/, $line;
    for my $i (0 .. $#data) {
      $values{$columns[$i]} = $data[$i]; }
  } # foreach my $row (split/\n/, $geneRows)
  return \%values;
} # sub geneValues

sub takeHeavySlot {				# lock one of the $heavySlots slot files, waiting up to $slotWaitSeconds seconds
  foreach my $second (0 .. $slotWaitSeconds) {
    foreach my $slot (1 .. $heavySlots) {
      my $slotFile = '/tmp/agr_simplemine_heavy_slot.' . $slot;
      open (my $fh, '>>', $slotFile) or next;
      if (flock($fh, LOCK_EX | LOCK_NB)) { $slotHandle = $fh; return 1; }
      close ($fh); }
    if ($second < $slotWaitSeconds) { sleep 1; } }
  return 0;
} # sub takeHeavySlot

sub queryList {
  my ($geneInput) = @_;					# gene list from form textarea or uploaded file
  my $nameCount = (defined $geneInput) ? ($geneInput =~ tr/\n//) : 0;
  if ( ($nameCount > $heavyNames) && !(&takeHeavySlot()) ) {
    print "Status: 503 Service Unavailable\nRetry-After: 60\nContent-type: text/html\n\n";
    my ($htmlheader, $htmlfooter) = &agrNew($htmltitle);
    print qq($htmlheader\nSimpleMine is busy with other large queries.  Please try again in a minute.<br/>\n$htmlfooter);
    return; }
#   print "Content-type: text/html\n\n";
  my ($var, $outputFormat)         = &getHtmlVar($query, 'outputFormat');
  ($var, my $caseSensitiveToggle)  = &getHtmlVar($query, 'caseSensitiveToggle');
  ($var, my $duplicatesToggle)     = &getHtmlVar($query, 'duplicatesToggle');
  ($var, my $possibleheaders)      = &getHtmlVar($query, 'headers');
  ($var, my $species)              = &getHtmlVar($query, 'species');
  my @possibleheaders = split/\t/, $possibleheaders;
  my @headers;
  foreach my $header (@possibleheaders) {
    ($var, my $headervalue)        = &getHtmlVar($query, $header);
    if ($headervalue) { push @headers, $header; } }
  unless ($outputFormat) { $outputFormat = 'download'; }
  my ($htmlheader, $htmlfooter) = ('', '');
  if ($outputFormat eq 'download') {
      print qq(Content-type: application/x-download\n);
      print qq(Content-Disposition: attachment; filename="simplemine_results.txt"\n\n); }
    elsif ($outputFormat eq 'plain') {
      print "Content-type: text/plain\n\n"; }
    elsif ($outputFormat eq 'html') {
      ($htmlheader, $htmlfooter) = &agrNew($htmltitle);
      $htmlheader =~ s|</head>|<link rel="stylesheet" href="https://stackpath.bootstrapcdn.com/bootstrap/4.4.1/css/bootstrap.min.css" integrity="sha384-Vkoo8x4CGsO3+Hhxv8T/Q5PaXtkKtu6ug5TOeNV6gBiFeWPGFN9MuhOf23Q9Ifjh" crossorigin="anonymous"></head>|;
      print "Content-type: text/html\n\n$htmlheader\n"; }
    else {
      print qq(Content-type: application/x-download\n);
      print qq(Content-Disposition: attachment; filename="simplemine_results.txt"\n\n); }
  my $versionFile = $files_path_base . 'version';
  undef $/;
  open (IN, "<$versionFile") or die "Cannot open $versionFile : $!";
  my $versionInfo = <IN>;
  close (IN) or die "Cannot close $versionFile : $!";
  $/ = "\n";
  my $output = '';
  my $additionalOutput = "";
#   my $geneNameToIdHashref = &populateGeneMap();
#   my %geneNameToId        = %$geneNameToIdHashref;
#   my ($errMessage, $dataMapHashref, $geneNameToIdHashref) = &populateFromFilesystem(\@files);
#   my ($errMessage, $dataMapHashref, $geneNameToIdHashref) = &populateFromFilesystem($species, $caseSensitiveToggle);
  my (@genes) = split/\n+/, $geneInput;
  my %wantedNames;					# the entered names, as they are looked up below
  foreach my $geneEntered (@genes) {
    my $name = $geneEntered;
    if ($name =~ m/\s+$/) { $name =~ s/\s+$//; }
    my ($gene) = lc($name);
    if ($caseSensitiveToggle eq 'caseSensitive') { $gene = $name; }
    $wantedNames{$gene}++; }
  my ($errMessage, $geneRowsHref, $fileColumnsAref, $geneNameToIdHashref) = &populateFromFilesystem($species, $caseSensitiveToggle, \%wantedNames);
  my %geneNameToId     = %$geneNameToIdHashref;
# for concise description, removed 2018 10 02
#   ($var, my $concisedescriptionFlag)        = &getHtmlVar($query, "Concise Description");
#   if ($concisedescriptionFlag) {
#     ($dataMapHashref)    = &populateConcise(\%dataMap);
#     %dataMap             = %$dataMapHashref; }
#   my $dataHeader = qq(Your Input\tGene);
  my $dataHeader = qq(Your Input);
#   foreach my $file (@files, "Concise") { $dataHeader .= "\t$dataMap{$file}{header}"; }
  foreach my $header (@headers) { $dataHeader .= "\t$header"; }
#   foreach my $file ("Concise") {  $dataHeader .= "\t$dataMap{$file}{header}"; }
# for concise description, removed 2018 10 02
#   if ($concisedescriptionFlag) {
#     push @headers, "Concise";
#     $dataHeader .= "\t$dataMap{Concise}{header}"; }
# Lines are converted to html as they are added, instead of converting copies of the whole output
# at the end: 'all genes in this species' for 'Any species' is about 1 GB of html.  2026 12 21
  my $tableCell = qq(</td><td style="max-width:50ch; vertical-align: top">);
  my $tableRow  = qq(</td></tr>\n<tr><td style="max-width:50ch; vertical-align: top">);
  my $addOutput = sub {
    my ($text) = @_;
    if ($outputFormat eq 'html') {
      $text =~ s|\t|$tableCell|g;
      $text =~ s|\n|$tableRow|g; }
    $output .= $text; };
  if ($outputFormat eq 'html') {
      $versionInfo =~ s|\n|<br/>|g;
      $output = qq($versionInfo<table border="1"><tr><td style="max-width:50ch;">); }
    else { $output = $versionInfo; }
  &$addOutput(qq($dataHeader\n));
  
# UNDO to remove some characters. 
#   if ($geneInput =~ m/[^\w\d\.\-\(\)\/]/) { $geneInput =~ s/[^\w\d\.\-\(\)\/]+/ /g; }
#   my (@genes) = split/\s+/, $geneInput;
  my %alreadyEntered;
  foreach my $geneEntered (@genes) {
    if ($geneEntered =~ m/\s+$/) { $geneEntered =~ s/\s+$//; }
    my ($gene) = lc($geneEntered);
    if ($caseSensitiveToggle eq 'caseSensitive') { $gene = $geneEntered; }
# print qq(GENE $gene G\n);
    next if ( ($alreadyEntered{$gene}) && ($duplicatesToggle eq 'merge') );
    my $geneId = 'not found';
    my $geneData;
    if ($geneNameToId{$species}{$gene}) {
# print qq(IN HASH $gene\n);
#         $geneId = $geneNameToId{$gene};
        my $count = 0; my $thisEntry;
        foreach my $geneId (sort keys %{ $geneNameToId{$species}{$gene} }) {
          $geneData = ''; $count++;
          my $geneValues = &geneValues($$geneRowsHref{$geneId}, $fileColumnsAref);
          foreach my $header (@headers) {
            if ($$geneValues{$header}) {
                $geneData .= "\t$$geneValues{$header}"; }
              else {
                $geneData .= "\tN.A."; }
          } # foreach my $header (@headers)
          $thisEntry .= qq(${geneEntered}$geneData\n);
        } # foreach my $geneId (sort keys %{ $geneNameToId{$species}{$gene} })
        if ($count == 1) { &$addOutput($thisEntry); }
          else { 
            &$addOutput(qq($geneEntered\tMultiple entries : $count\n));
            unless ($alreadyEntered{$gene}) {			# Chris doesn't want duplicate entries that have multiple genes to show up duplicate times at the bottom
              $additionalOutput .= qq($thisEntry); } }
      }
      else {
        $geneData = "not found";
        &$addOutput(qq($geneEntered\t$geneData\n)); }
    $alreadyEntered{$gene}++;
#     $output .= qq($geneEntered\t$geneData\n);
  } # foreach my $gene (@genes)
  if ($additionalOutput) { 
    &$addOutput("Multiple Output Below\n");
    &$addOutput($additionalOutput); }
  my $lastNewline = ($outputFormat eq 'html') ? $tableRow : "\n";	# drop the newline after the last line
  if (substr($output, -length($lastNewline)) eq $lastNewline) { substr($output, -length($lastNewline)) = ''; }
  if ($outputFormat eq 'html') { $output .= qq(</td></tr></table>); }
  print $output;
  if ($outputFormat eq 'html') { print $htmlfooter; }
} # sub queryList

sub frontPage {
  print "Content-type: text/html\n\n";
  my ($htmlheader, $htmlfooter) = &agrNew($htmltitle);
  $htmlheader =~ s|</head>|<link rel="stylesheet" href="https://stackpath.bootstrapcdn.com/bootstrap/4.4.1/css/bootstrap.min.css" integrity="sha384-Vkoo8x4CGsO3+Hhxv8T/Q5PaXtkKtu6ug5TOeNV6gBiFeWPGFN9MuhOf23Q9Ifjh" crossorigin="anonymous"></head>|;
  print "$htmlheader\n";		# make beginning of HTML page
  my $action;                   # what user clicked
  unless ($action = $query->param('action')) { $action = 'none'; }
  &showFraqForm();
  print "$htmlfooter"; 		# make end of HTML page
} # sub frontPage

# sub populateGeneMap {
#   my %geneNameToId;
#   my @tables = qw( gin_wbgene gin_seqname gin_synonyms gin_locus );
# #   my @tables = qw( gin_seqname gin_synonyms gin_locus );
#   foreach my $table (@tables) {
#     my $result = $dbh->prepare( "SELECT * FROM $table;" );
#     $result->execute();
#     while (my @row = $result->fetchrow()) {
#       my $id                 = "WBGene" . $row[0];
#       my $name               = $row[1];
#       my ($lcname)           = lc($name);
#       $geneNameToId{$lcname} = $id; } }
#   return \%geneNameToId;
# } # sub populateGeneMap
 

sub showFraqForm {
  print qq(<h3>SimpleMine: Batch Download Essential Information for A List of Genes</h3><br/>\n);
#   print qq(Gene mappings to gene identifiers, Tissue-LifeStage, RNAi-Phenotype, Allele-Phenotype, ConciseDescription.<br/><br/>);
#   print qq(Gene mappings to gene identifiers, ConciseDescription, Mouse/Rat/ZebraFish/Fly/Worm/Yeast Homologs.<br/><br/>);
  print qq(Follow these steps to get information including gene identifier, description, disease association, expression, variants, Interaction and orthologs in other species.<br/><br/>);
#   print qq(<form method="post" id="form" action="pub/cgi-bin/forms/agr_simplemine.cgi" enctype="multipart/form-data">\n);
# posting action without path doesn't work here for some reason, but don't know if fuller path will mess with agr reverse proxy.  2023 02 22
# posting action with path now doesn't work here, and still don't know if fuller path will mess with agr reverse proxy.  2023 09 14
  print qq(<form method="post" id="form" action="agr_simplemine.cgi" enctype="multipart/form-data">\n);
  my %species;
#   $species{'MIX'} = 'Any species';	# added at the end below instead of using a tied hash
  $species{'WB'} = 'Caenorhabditis elegans';
  $species{'ZFIN'} = 'Danio rerio';
  $species{'FB'} = 'Drosophila melanogaster';
  $species{'HUMAN'} = 'Homo sapiens';
  $species{'MGI'} = 'Mus musculus';
  $species{'RGD'} = 'Rattus norvegicus';
  $species{'SGD'} = 'Saccharomyces cerevisiae';
  $species{'XBXL'} = 'Xenopus laevis';
  $species{'XBXT'} = 'Xenopus tropicalis';
  my $select_size = scalar keys %species;
  $select_size++; 			# to account for any species added at the end
  print qq(<span style="font-weight:bold">Step 1: Select species of the genes that you will enter (Required)</span>\n);
  print qq(<span style="color: rgb(6, 199, 41); font-weight: bold; cursor: pointer;" title="'Any Species' search will return matches in all species with much longer time to load the results." onmouseover="this.style.cursor='pointer'" onclick="if (document.getElementById('species_help').style.display === 'none') { document.getElementById('species_help').style.display = ''; } else { document.getElementById('species_help').style.display = 'none'; } ">?</span><br>\n);
  print qq(<span id="species_help" style="display: none; font-weight:normal">"Any Species" search will return matches in all species with much longer time to load the results.<br></span>\n);
  print qq(<select id="species" name="species" size="$select_size" onchange="document.getElementById('query_list').disabled=false; document.getElementById('query_list_text').style.display='none'; document.getElementById('query_uploaded_file').disabled=false; document.getElementById('query_uploaded_file_text').style.display='none';">);
  foreach my $species (sort { $species{$a} cmp $species{$b} } keys %species) {
    my $selected = ''; # if ($species eq 'HUMAN') { $selected = 'selected="selected"'; }
    print qq(<option $selected value="$species">$species{$species}</option>);
  }
  print qq(<option value="MIX">Any species (slow)</option>);
  print qq(</select>\n);
  print qq(<br/><br/>\n);

#   my $select_size = scalar @files;
#   print qq(Select your datatype :<br>\n);
#   print qq(<select name="sourceFile" size="$select_size">);
#   foreach my $file (@files) {
#     print qq(<option>$file</option>);
#   } # foreach my $file (@files)
#   print qq(</select>\n);
#   print qq(<br/><br/>\n);
  print qq(<span style="font-weight:bold">Step 2: Choose input/output format</span><br/>);
  print qq(<input type="radio" name="caseSensitiveToggle" value="caseInsensitive" checked="checked"> case insensitive input<br/>);
  print qq(<input type="radio" name="caseSensitiveToggle" value="caseSensitive"> case sensitive input<br/>);
  print qq(<br/>);

  print qq(<input type="radio" name="outputFormat" value="html" checked="checked"> display results in HTML format<br/>);
  print qq(<input type="radio" name="outputFormat" value="download"> download results as a tab-delimited file);
  print qq(<span style="color: rgb(6, 199, 41); font-weight: bold; cursor: pointer;" title="Some data fields may contain too many contents to fit into a cell in Excel. To avoid Excel converting some gene names (such as mar-5 and oct-1) into dates, the cell format has to be 'text' rather than 'general'." onmouseover="this.style.cursor='pointer'" onclick="if (document.getElementById('download_help').style.display === 'none') { document.getElementById('download_help').style.display = ''; } else { document.getElementById('download_help').style.display = 'none'; } ">?</span><br>\n);
  print qq(<span id="download_help" style="display: none; font-weight:normal">Some data fields may contain too many contents to fit into a cell in Excel. To avoid Excel converting some gene names (such as mar-5 and oct -1) into dates, the cell format has to be 'text' rather than 'general'.<br></span>\n);
  print qq(<br/>);

  print qq(<input type="radio" name="duplicatesToggle" value="merge" checked="checked"> merge duplicate gene entries in results<br/>);
  print qq(<input type="radio" name="duplicatesToggle" value="duplicates"> keep duplicate gene entries in results<br/>);


  print qq(<br/>);
  print qq(<span style="font-weight:bold">Step 3: Choose types of information to retrieve</span><br/>);
  my %columns;
  tie %columns, "Tie::IxHash";

# from a multi-line category file
  my $filepath = $files_path_base . 'category_headers';		
  open (IN, "<$filepath") or die "Cannot open $filepath : $!";
  while (my $line = <IN>) {
    chomp $line;
    my @line = split/\t/, $line;
    my $category = shift @line;
    print qq(<br/><span style="font-style: italic">$category</span><br/>\n);
    foreach my $column (@line) {
      next unless $column;
      $columns{$column}++;
      print qq(<input type="checkbox" name="$column" value="$column" checked="checked"> $column<br/>); }
  } # while (my $line = <IN>)
  close (IN) or die "Cannot close $filepath : $!";
  print qq(<br/>);


# from a single line source file
# #   foreach my $file (@files) {
#     my $filepath = $files_path_base . 'headers';			# to get from local files
#     open (IN, "<$filepath") or die "Cannot open $filepath : $!";
#     my $header = <IN>;
#     chomp $header;
#     close (IN) or die "Cannot close $filepath : $!";
#     my (@columns) = split/\t/, $header;
#     foreach (@columns) { $columns{$_}++; } 
# #   }
#   delete $columns{'Gene'};				# not sure why need to delete this
# #   $columns{"Concise Description"}++;			# coming from postgres

  my $headers = join"\t", keys %columns;
  print qq(<input type="hidden" name="headers" value="$headers"/>);
  print qq(<input type="checkbox" id="select all" name="select all" value="select all" checked="checked" onclick="var inputs = document.getElementsByTagName('input'); for(var i = 0; i < inputs.length; i++) { if(inputs[i].type == 'checkbox') { inputs[i].checked = document.getElementById('select all').checked; } }"> Set All Checkboxes<br/><br/>);	# set state of all checkboxes to this state

#   foreach my $column (keys %columns) {
#     print qq(<input type="checkbox" name="$column" value="$column" checked="checked"> $column<br/>); }


# for concise description, removed 2018 10 02
#   print qq(<input type="checkbox" name="Concise Description" value="Concise Description" checked="checked"> Concise Description<br/>);				# not part of general headers, comes from postgres
  print qq(<br/>\n);
  print qq(<span style="font-weight:bold">Step 4: Query <input type="submit" name="action" id="query_all" value="all genes in this species"> or</span><br/>\n);
  print qq(<span style="font-weight:bold">Enter or upload a list of gene names here</span><br/>(One gene per line, enter official MOD gene names or IDs, NCBI, UniProt, PANTHER or ENSEMBL IDs)<br/>);	# some genes have spaces in them, e.g. fly gene "suppressor of white-apricot"
#   print qq(<span style="font-weight:bold">Step 4: Enter or upload a list of gene names here</span><br/>(One gene per line, enter official MOD gene names or IDs, NCBI, UniProt, PANTHER or ENSEMBL IDs)<br/>);	# some genes have spaces in them, e.g. fly gene "suppressor of white-apricot"
#   print qq(<span style="font-weight:bold">Step 4: Enter or upload a list of gene names here</span><br/>(one gene per line, or separate with spaces, not punctuation)<br/>);
#   print qq(Enter list of gene names here (one gene per line, or separate with spaces, not punctuation) :<br/>);
#   print qq(Enter list of gene names here :<br/>);
  print qq(<textarea id="geneInput" name="geneInput" rows="20" cols="80"></textarea><br/>\n);
  print qq(<br/><input type="submit" name="action" id="query_list" value="query list" disabled><span id="query_list_text">Select a species to enable this button</span><br/>\n);
  print qq(<br/><br/>\n);
  print qq(Upload a file with gene names :<br/>);
  print qq(<input type="file" name="geneNamesFile" /><br/>);
  print qq(<br/><input type="submit" name="action" id="query_uploaded_file" value="query uploaded file" disabled><span id="query_uploaded_file_text">Select a species to enable this button</span><br/>\n);
#   print qq(<br/><input type="submit" name="action" value="query all C elegans"><br/>\n);
  print qq(<br/><br/>);

  print qq(</form>\n);
} # sub showFraqForm


sub showIp {
  print "Content-type: text/html\n\n";
  my $title = 'Your IP';
  my ($header, $footer) = &agrNew($title);
  print "$header\n";		# make beginning of HTML page
  my $action;                   # what user clicked
  unless ($action = $query->param('action')) { $action = 'none'; }
  print "Your IP is : $host<BR>\n";
  print "$footer"; 		# make end of HTML page
} # sub showIp

sub agrNew {
  my $title = shift;
  unless ($title) { $title = ''; }      # init title in case blank
  my $url = $ENV{THIS_HOST_AS_BASE_URL} . "files/pub/agrheader/agr_header_footer.html";
  my $version = '6.0.0';			# hardcoded default
  my $page = get $url;
  my $version_file = '/usr/caltech_curation_files/pub/wen/agrSimpleMine/sourceFile/version';
  $/ = undef;
  open (IN, "<$version_file") or warn "Cannot open : $version_file";
  my $version_file = <IN>;
  close (IN) or warn "Cannot close : $version_file";
  $/ = "\n";
  if ($version_file =~ m/Version: (.*)\n/) { $version = $1; }
  $page =~ s/VERSION_PLACEHOLDER/$version/;
  my $logo_url = $ENV{THIS_HOST_AS_BASE_URL} . "/files/pub/agrheader/alliance_logo_agr.5d74de29913e6faf4e40.png";
  $page =~ s/LOGO_PLACEHOLDER/$logo_url/;
#   my $page = get "http://tazendra.caltech.edu/~azurebrd/agr/agrheader/agr_header_footer.html";
#   $page =~ s/href="\//href="http:\/\/www.wormbase.org\//g;
#   $page =~ s/src="/src="http:\/\/www.wormbase.org/g;
  my ($header, $footer) = $page =~ m/^(.*?)\s+DIVIDER\s+(.*?)$/s;  # 2006 11 20    # get this from tazendra's script result.
  $header =~ s/<title>.*?<\/title>/<title>$title<\/title>/g;
  return ($header, $footer);
} # sub agrNew



